from ursina import *
from ursina.prefabs.first_person_controller import FirstPersonController
from pathlib import Path
import random
import math
import traceback

app = Ursina(title='深渊地牢 - 3D 战术闯关', borderless=False)


def setup_chinese_font():
    candidates = [
        (Path('C:/Windows/Fonts'), ['simhei.ttf', 'Deng.ttf', 'msyh.ttc', 'simsun.ttc']),
        (Path('/System/Library/Fonts'), ['STHeiti Light.ttc', 'PingFang.ttc']),
        (Path('/usr/share/fonts/truetype/wqy'), ['wqy-zenhei.ttc']),
        (Path('/usr/share/fonts/opentype/noto'), ['NotoSansCJK-Regular.ttc']),
    ]
    for folder, names in candidates:
        if folder.exists():
            for name in names:
                if (folder / name).exists():
                    application.fonts_folder = folder
                    Text.default_font = name
                    Text.default_resolution = 64
                    return True
    return False


setup_chinese_font()

FOG_COLOR = color.rgb32(14, 12, 22)
window.color = FOG_COLOR
scene.fog_color = FOG_COLOR
scene.fog_density = (24, 130)

CELL_SIZE = 5.0
WALL_HEIGHT = 5.6
MAX_PLAYER_SPEED = 10.5
MIN_DASH_CD = 0.55
MAX_WEAPON_SLOTS = 4
POTION_HEAL_PCT = 0.15
POTION_PRICE = 25
MAGAZINE_PRICE = 15
SPATIAL_BUCKET = 12.0

UPGRADE_CONFIGS = {
    'melee': {'base': 45, 'step': 7},
    'speed': {'base': 50, 'step': 10},
    'hp': {'base': 60, 'step': 10},
    'gun_dmg': {'base': 50, 'step': 9},
    'mag': {'base': 55, 'step': 10},
}

level_root = Entity()

BIOMES = [
    {'name': '远古墓穴', 'fog': color.rgb32(14, 14, 24), 'floor': color.rgb32(46, 44, 60), 'wall': (65, 88)},
    {'name': '熔岩地库', 'fog': color.rgb32(28, 12, 10), 'floor': color.rgb32(50, 32, 30), 'wall': (75, 95)},
    {'name': '虚空圣殿', 'fog': color.rgb32(18, 10, 28), 'floor': color.rgb32(36, 28, 54), 'wall': (55, 80)},
]

GUN_CONFIGS = {
    'pistol': {'name': '手枪', 'dmg': 26, 'cd': 0.28, 'speed': 42, 'spread': 0.042, 'ads_spread': 0.012, 'ads_fov': 66, 'recoil': 0.14, 'pierce': False, 'mag': 12, 'reload': 1.05, 'col': color.yellow},
    'deagle': {'name': '沙漠之鹰', 'dmg': 64, 'cd': 0.50, 'speed': 52, 'spread': 0.038, 'ads_spread': 0.009, 'ads_fov': 62, 'recoil': 0.34, 'pierce': False, 'mag': 7, 'reload': 1.35, 'col': color.gold},
    'minigun': {'name': '加特林', 'dmg': 10, 'cd': 0.072, 'speed': 46, 'spread': 0.088, 'ads_spread': 0.042, 'ads_fov': 72, 'recoil': 0.055, 'pierce': False, 'mag': 65, 'reload': 2.15, 'col': color.cyan},
    'sniper': {'name': '狙击枪', 'dmg': 145, 'cd': 0.90, 'speed': 92, 'spread': 0.065, 'ads_spread': 0.0015, 'ads_fov': 28, 'recoil': 0.48, 'pierce': True, 'mag': 4, 'reload': 1.75, 'col': color.lime},
}


class GameState:
    floor = 1
    bosses_killed = 0
    is_boss_floor = False
    boss_activated = False
    boss_gate_door = None
    boss_trigger_z = 42.0
    arena_bounds = (10.0, 80.0, 10.0, 80.0, 45.0, 45.0)
    paused = False
    settings_open = False
    game_over = False
    minimap_enabled = True
    hitstop_timer = 0.0
    grid_size = 40
    grid = []
    floor_h = []
    explored = []
    pillars = []
    obstacle_boxes = []
    obstacle_grid = {}
    rooms = {}
    enemies = []
    chests = []
    loot_items = []
    coins = []
    doors = []
    combat_rooms = []
    projectiles = []
    enemy_projectiles = []
    sparks = []
    hazards = []
    dynamic_zones = []
    dynamic_zone_timer = 4.5
    shockwaves = []
    orbital_strikes = []
    portal = None
    shop_shrine = None
    boss = None
    seraph_idols = []
    weakness_lamp = None


state = GameState()
_last_err = ''


def log_runtime_error():
    global _last_err
    err = traceback.format_exc()
    if err != _last_err:
        _last_err = err
        print(err)
        with open('error_log.txt', 'w', encoding='utf-8') as f:
            f.write(err)
        if 'banner_text' in globals():
            show_banner('运行异常（已写入 error_log.txt）', color.red, 4.0)


def kill_entity_safe(ent):
    for seq in list(getattr(ent, 'animations', [])):
        try:
            seq.kill()
        except Exception:
            pass
    destroy(ent)


def segment_point_dist(a, b, p):
    ab = b - a
    len_sq = ab.length_squared()
    if len_sq < 1e-8:
        return distance(a, p)
    t = clamp((p - a).dot(ab) / len_sq, 0.0, 1.0)
    return distance(a + ab * t, p)


def world_to_grid(wx, wz):
    return int(math.floor(wx / CELL_SIZE + 0.5)), int(math.floor(wz / CELL_SIZE + 0.5))


def register_obstacle_box(px, pz, sx, sy, sz, pos_y):
    hw, hd = sx * 0.5, sz * 0.5
    y_min, y_max = pos_y - sy * 0.5, pos_y + sy * 0.5
    box = (px, pz, hw, hd, y_min, y_max)
    state.obstacle_boxes.append(box)
    bx0 = int(math.floor((px - hw) / SPATIAL_BUCKET))
    bx1 = int(math.floor((px + hw) / SPATIAL_BUCKET))
    bz0 = int(math.floor((pz - hd) / SPATIAL_BUCKET))
    bz1 = int(math.floor((pz + hd) / SPATIAL_BUCKET))
    for bx in range(bx0, bx1 + 1):
        for bz in range(bz0, bz1 + 1):
            state.obstacle_grid.setdefault((bx, bz), []).append(box)


def get_ground_y(wx, wz):
    gx, gz = world_to_grid(wx, wz)
    y = state.floor_h[gx][gz] if 0 <= gx < state.grid_size and 0 <= gz < state.grid_size else 0.0
    bk = (int(math.floor(wx / SPATIAL_BUCKET)), int(math.floor(wz / SPATIAL_BUCKET)))
    for px, pz, hw, hd, y_min, y_max in state.obstacle_grid.get(bk, ()):
        if y_max < 3.0 and abs(wx - px) <= hw and abs(wz - pz) <= hd:
            y = max(y, y_max)
    return y


def is_blocked_for_enemy(wx, wz, radius, enemy_y):
    for cx, cz in ((wx - radius, wz - radius), (wx + radius, wz - radius), (wx - radius, wz + radius), (wx + radius, wz + radius)):
        gx, gz = world_to_grid(cx, cz)
        if not (0 <= gx < state.grid_size and 0 <= gz < state.grid_size) or state.grid[gx][gz] == 1:
            return True
    bx0 = int(math.floor((wx - radius) / SPATIAL_BUCKET))
    bx1 = int(math.floor((wx + radius) / SPATIAL_BUCKET))
    bz0 = int(math.floor((wz - radius) / SPATIAL_BUCKET))
    bz1 = int(math.floor((wz + radius) / SPATIAL_BUCKET))
    for bx in range(bx0, bx1 + 1):
        for bz in range(bz0, bz1 + 1):
            for px, pz, hw, hd, y_min, y_max in state.obstacle_grid.get((bx, bz), ()):
                if abs(wx - px) < hw + radius and abs(wz - pz) < hd + radius and y_min < enemy_y + 2.2 and y_max - enemy_y > 1.35:
                    return True
    for d in state.doors:
        if not d.is_open:
            hx = (0.45 if d.along_x else CELL_SIZE * 0.5) + radius
            hz = (CELL_SIZE * 0.5 if d.along_x else 0.45) + radius
            if abs(wx - d.x) < hx and abs(wz - d.z) < hz:
                return True
    if state.shop_shrine and abs(wx - state.shop_shrine.x) < 0.85 + radius and abs(wz - state.shop_shrine.z) < 0.85 + radius:
        return True
    return False


def check_projectile_segment_world(p0, p1):
    dx, dy, dz = p1.x - p0.x, p1.y - p0.y, p1.z - p0.z
    seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
    if seg_len < 1e-6:
        return None
    gs = state.grid_size
    ceil_y = (11.5 if state.is_boss_floor else WALL_HEIGHT) - 0.05
    n_steps = max(1, int(math.ceil(seg_len / 0.45)))
    closed_doors = [
        (d.x, d.z, 0.30 if d.along_x else CELL_SIZE * 0.5, CELL_SIZE * 0.5 if d.along_x else 0.30)
        for d in state.doors if not d.is_open
    ]
    grid = state.grid
    floor_h = state.floor_h
    obs_grid = state.obstacle_grid
    for i in range(1, n_steps + 1):
        t = i / n_steps
        sx = p0.x + dx * t
        sy = p0.y + dy * t
        sz = p0.z + dz * t
        if sy >= ceil_y or sy <= -4.0:
            return Vec3(sx, sy, sz)
        gx = int(math.floor(sx / CELL_SIZE + 0.5))
        gz = int(math.floor(sz / CELL_SIZE + 0.5))
        if not (0 <= gx < gs and 0 <= gz < gs) or grid[gx][gz] == 1 or sy <= floor_h[gx][gz]:
            return Vec3(sx, sy, sz)
        if sy <= WALL_HEIGHT:
            for ddx, ddz, dhx, dhz in closed_doors:
                if abs(sx - ddx) <= dhx and abs(sz - ddz) <= dhz:
                    return Vec3(sx, sy, sz)
        bk = (int(math.floor(sx / SPATIAL_BUCKET)), int(math.floor(sz / SPATIAL_BUCKET)))
        for px, pz, hw, hd, y_min, y_max in obs_grid.get(bk, ()):
            if y_min <= sy <= y_max and abs(sx - px) <= hw and abs(sz - pz) <= hd:
                return Vec3(sx, sy, sz)
    return None


def find_nearest_free_pos(wx, wz, radius, ref_y=None, max_search=9.0):
    gy = get_ground_y(wx, wz) if ref_y is None else ref_y
    if not is_blocked_for_enemy(wx, wz, radius, gy):
        return wx, wz
    for dist in (0.6, 1.2, 2.0, 2.8, 3.8, 4.8, 6.0, 7.5, 9.0):
        if dist > max_search:
            break
        for i in range(16):
            ang = i * (math.pi / 8.0)
            tx, tz = wx + math.cos(ang) * dist, wz + math.sin(ang) * dist
            if not is_blocked_for_enemy(tx, tz, radius, get_ground_y(tx, tz)):
                return tx, tz
    return wx, wz


def move_enemy_safe(enemy, dx, dz):
    r = enemy.move_radius
    cur_gy = get_ground_y(enemy.x, enemy.z)
    if is_blocked_for_enemy(enemy.x, enemy.z, r, cur_gy):
        enemy.x, enemy.z = find_nearest_free_pos(enemy.x, enemy.z, r, cur_gy)
        return True
    moved = False
    if abs(dx) > 0.0001 and not is_blocked_for_enemy(enemy.x + dx, enemy.z, r, get_ground_y(enemy.x + dx, enemy.z)):
        enemy.x += dx
        moved = True
    if abs(dz) > 0.0001 and not is_blocked_for_enemy(enemy.x, enemy.z + dz, r, get_ground_y(enemy.x, enemy.z + dz)):
        enemy.z += dz
        moved = True
    return moved


def move_enemy_smart(enemy, desired_dir, speed, dt):
    d = Vec3(desired_dir.x, 0, desired_dir.z)
    if d.length() < 0.001:
        return
    d = d.normalized()
    step = min(speed * dt, 0.45)
    if step <= 0.0001:
        return
    r = enemy.move_radius
    cur_gy = get_ground_y(enemy.x, enemy.z)
    if is_blocked_for_enemy(enemy.x, enemy.z, r, cur_gy):
        enemy.x, enemy.z = find_nearest_free_pos(enemy.x, enemy.z, r + 0.25, cur_gy)
        return
    enemy.steer_lock_timer = max(0.0, getattr(enemy, 'steer_lock_timer', 0.0) - dt)
    probe = clamp(step * 2.0, 0.55, 1.35)
    px, pz = enemy.x + d.x * probe, enemy.z + d.z * probe
    if enemy.steer_lock_timer <= 0 and not is_blocked_for_enemy(px, pz, r, get_ground_y(px, pz)):
        if move_enemy_safe(enemy, d.x * step, d.z * step):
            return
    sign = getattr(enemy, 'steer_sign', 1)
    base_ang = math.atan2(d.z, d.x)
    for deg in (35 * sign, 60 * sign, 85 * sign, 110 * sign, -35 * sign, -60 * sign, -85 * sign, -110 * sign, 145 * sign, -145 * sign):
        ang = base_ang + math.radians(deg)
        dx, dz = math.cos(ang), math.sin(ang)
        nx, nz = enemy.x + dx * step, enemy.z + dz * step
        tx, tz = enemy.x + dx * probe, enemy.z + dz * probe
        if not is_blocked_for_enemy(nx, nz, r, get_ground_y(nx, nz)) and not is_blocked_for_enemy(tx, tz, r, get_ground_y(tx, tz)):
            enemy.x, enemy.z = nx, nz
            enemy.steer_lock_timer = 0.40
            if deg * sign < 0:
                enemy.steer_sign = -sign
            return
    for deg in (90 * sign, -90 * sign, 135 * sign, -135 * sign, 180):
        ang = base_ang + math.radians(deg)
        nx, nz = enemy.x + math.cos(ang) * step, enemy.z + math.sin(ang) * step
        if not is_blocked_for_enemy(nx, nz, r, get_ground_y(nx, nz)):
            enemy.x, enemy.z = nx, nz
            return


# ================= 1. 玩家控制器 =================
class DungeonPlayer(FirstPersonController):
    def __init__(self, **kwargs):
        super().__init__(height=1.85, speed=6.8, jump_height=0, gravity=0, **kwargs)
        self.cursor.color = color.cyan
        self.cursor.scale = 0.008
        self.mouse_sens_val = 40
        self.mouse_sensitivity = Vec2(40, 40)

        self.vy = 0.0
        self.grounded = True
        self.coyote_timer = 0.0
        self.jump_buffer = 0.0
        self.JUMP_VEL = 9.4
        self.GRAVITY_UP = 20.5
        self.GRAVITY_DOWN = 26.0

        self.max_hp = 100
        self.hp = 100
        self.gold = 45
        self.potions = 0
        self.magazines = 4
        self.melee_dmg = 42
        self.gun_dmg_mult = 1.0
        self.base_speed = 6.8
        self.mag_mult = 1.0
        self.reload_mult = 1.0
        self.upgrade_counts = {'melee': 0, 'speed': 0, 'hp': 0, 'gun_dmg': 0, 'mag': 0}

        self.weapons = ['sword', 'pistol']
        self.ammo = {'pistol': 12}
        self.active_idx = 0
        self.active_slot = 'sword'

        self.attack_timer = 0.0
        self.swing_timer = 0.0
        self.swing_duration = 0.25
        self.combo_side = 1
        self.spread_bloom = 0.0

        self.shield_raised = False
        self.shield_cd = 0.8
        self.shield_cd_timer = 0.0
        self.shield_bash_timer = 0.0

        self.reload_timer = 0.0
        self.reload_total = 1.0
        self.is_ads = False
        self.gun_recoil = 0.0
        self.muzzle_timer = 0.0

        self.dash_cd = 1.10
        self.dash_cd_timer = 0.0
        self.dash_active_timer = 0.0
        self.dash_duration = 0.20
        self.dash_dir = Vec3(0, 0, 0)
        self.dash_speed = 24.0
        self.dash_roll_target = 0.0
        self.dash_tilt_sign = 1
        self.invuln_timer = 0.0
        self.hazard_tick = 0.0
        self.hazard_stacks = 0
        self.hazard_out_timer = 0.0
        self.snare_timer = 0.0
        self.blind_timer = 0.0

        self.searching_chest = None
        self.search_timer = 0.0
        self.shake_timer = 0.0
        self.shake_intensity = 0.0

        self.sword_pivot = Entity(parent=camera, position=(0.56, -0.36, 0.85), rotation=(12, -18, 12))
        Entity(parent=self.sword_pivot, model='cube', color=color.rgb32(90, 60, 40), scale=(0.07, 0.35, 0.07), position=(0, -0.2, 0))
        Entity(parent=self.sword_pivot, model='cube', color=color.gold, scale=(0.30, 0.055, 0.10), position=(0, 0, 0))
        Entity(parent=self.sword_pivot, model='cube', color=color.rgb32(190, 240, 255), scale=(0.09, 1.15, 0.035), position=(0, 0.56, 0))
        self.slash_arc = Entity(parent=camera, model='quad', color=color.cyan, scale=(1.9, 0.16), position=(0, -0.05, 1.15), rotation=(0, 0, -25), enabled=False)
        self.slash_arc.alpha = 0.6

        self.shield_pivot = Entity(parent=camera, position=(-0.44, -0.26, 0.72), rotation=(5, 16, 0), enabled=False)
        Entity(parent=self.shield_pivot, model='cube', color=color.rgb32(45, 65, 95), scale=(0.58, 0.78, 0.07))
        Entity(parent=self.shield_pivot, model='cube', color=color.gold, scale=(0.62, 0.08, 0.09), position=(0, 0.35, 0))
        Entity(parent=self.shield_pivot, model='cube', color=color.gold, scale=(0.62, 0.08, 0.09), position=(0, -0.35, 0))
        self.shield_core = Entity(parent=self.shield_pivot, model='cube', color=color.cyan, scale=(0.24, 0.42, 0.09), position=(0, 0, -0.01))

        self.gun_pivot = Entity(parent=camera, position=(0.45, -0.32, 0.78), enabled=False)
        self.gun_models = {}

        m_pistol = Entity(parent=self.gun_pivot)
        Entity(parent=m_pistol, model='cube', color=color.rgb32(55, 60, 70), scale=(0.08, 0.09, 0.40), position=(0, 0.05, 0.12))
        Entity(parent=m_pistol, model='cube', color=color.rgb32(40, 35, 30), scale=(0.07, 0.18, 0.09), position=(0, -0.06, -0.02), rotation_x=15)
        self.gun_models['pistol'] = m_pistol

        m_deagle = Entity(parent=self.gun_pivot, enabled=False)
        Entity(parent=m_deagle, model='cube', color=color.rgb32(205, 210, 220), scale=(0.10, 0.12, 0.54), position=(0, 0.06, 0.18))
        Entity(parent=m_deagle, model='cube', color=color.gold, scale=(0.105, 0.03, 0.50), position=(0, 0.11, 0.18))
        Entity(parent=m_deagle, model='cube', color=color.rgb32(30, 30, 35), scale=(0.08, 0.21, 0.11), position=(0, -0.08, -0.02), rotation_x=18)
        self.gun_models['deagle'] = m_deagle

        m_mini = Entity(parent=self.gun_pivot, enabled=False)
        Entity(parent=m_mini, model='cube', color=color.rgb32(45, 50, 60), scale=(0.24, 0.22, 0.42), position=(0.05, -0.06, 0.08))
        self.minigun_barrels = Entity(parent=m_mini, position=(0.05, -0.04, 0.45))
        for ang in range(0, 360, 60):
            rad = math.radians(ang)
            Entity(parent=self.minigun_barrels, model='cube', color=color.rgb32(150, 165, 180), scale=(0.035, 0.035, 0.65), position=(math.cos(rad) * 0.065, math.sin(rad) * 0.065, 0))
        Entity(parent=m_mini, model='cube', color=color.cyan, scale=(0.26, 0.03, 0.05), position=(0.05, -0.04, 0.62))
        self.gun_models['minigun'] = m_mini

        m_sniper = Entity(parent=self.gun_pivot, enabled=False)
        Entity(parent=m_sniper, model='cube', color=color.rgb32(38, 48, 42), scale=(0.09, 0.11, 0.72), position=(0, 0.02, 0.15))
        Entity(parent=m_sniper, model='cube', color=color.rgb32(130, 145, 160), scale=(0.045, 0.045, 0.75), position=(0, 0.05, 0.65))
        Entity(parent=m_sniper, model='cube', color=color.rgb32(25, 25, 30), scale=(0.06, 0.06, 0.28), position=(0, 0.12, 0.14))
        Entity(parent=m_sniper, model='cube', color=color.lime, scale=(0.05, 0.015, 0.40), position=(0, 0.05, 0.65))
        self.gun_models['sniper'] = m_sniper

        self.muzzle_flash = Entity(parent=self.gun_pivot, model='quad', color=color.yellow, scale=0.35, position=(0, 0.06, 0.78), enabled=False)

    def get_max_mag(self, gid):
        return max(1, int(round(GUN_CONFIGS[gid]['mag'] * self.mag_mult)))

    def set_sensitivity(self, val):
        self.mouse_sens_val = int(clamp(val, 5, 120))

    def add_shake(self, duration=0.14, intensity=0.04):
        self.shake_timer = max(self.shake_timer, duration)
        self.shake_intensity = max(self.shake_intensity, intensity)

    def cancel_search(self, msg=None):
        if self.searching_chest is not None:
            self.searching_chest = None
            self.search_timer = 0.0
            search_ui_group.enabled = False
            if msg:
                show_banner(msg, color.orange, 1.2)

    def use_potion(self):
        if state.game_over or state.paused or state.settings_open:
            return
        if self.potions <= 0:
            show_banner('没有血瓶！可在商店购买或搜索宝箱获取！', color.red, 1.5)
            return
        if self.hp >= self.max_hp:
            show_banner('生命值已满，无需使用血瓶！', color.yellow, 1.2)
            return
        self.potions -= 1
        heal_amt = max(1, int(round(self.max_hp * POTION_HEAL_PCT)))
        self.hp = min(self.max_hp, self.hp + heal_amt)
        heal_flash.enabled = True
        heal_flash.alpha = 0.36
        show_banner(f'使用了急救血瓶！恢复 +{heal_amt} 生命值（15%生命上限）！', color.lime, 1.6)
        update_hud()

    def equip_index(self, idx):
        if not (0 <= idx < len(self.weapons)):
            return
        self.active_idx = idx
        slot_name = self.weapons[idx]
        self.reload_timer = 0.0
        self.is_ads = False
        self.shield_raised = False
        scope_overlay.enabled = False
        self.active_slot = slot_name

        self.sword_pivot.enabled = (slot_name == 'sword')
        self.shield_pivot.enabled = (slot_name == 'shield')
        self.gun_pivot.enabled = (slot_name in GUN_CONFIGS)
        if slot_name != 'sword':
            self.slash_arc.enabled = False
        if slot_name in GUN_CONFIGS:
            for g_id, model_ent in self.gun_models.items():
                model_ent.enabled = (g_id == slot_name)
        update_hud()

    def cycle_weapon(self, step=1):
        self.equip_index((self.active_idx + step) % len(self.weapons))

    def start_reload(self):
        if self.active_slot not in GUN_CONFIGS or self.reload_timer > 0:
            return
        gid = self.active_slot
        if self.ammo.get(gid, 0) >= self.get_max_mag(gid):
            return
        if self.magazines <= 0:
            show_banner('背包没有备用弹匣！请在商店购买弹匣！', color.red, 1.8)
            return
        self.is_ads = False
        scope_overlay.enabled = False
        self.reload_total = max(0.4, GUN_CONFIGS[gid]['reload'] * self.reload_mult)
        self.reload_timer = self.reload_total
        update_hud()

    def jump(self):
        pass

    def request_jump(self):
        if self.snare_timer > 0:
            show_banner('已被禁锢！无法跳跃！', color.magenta, 0.7)
            return
        self.jump_buffer = 0.12

    def update_vertical(self, dt):
        self.jump_buffer = max(0.0, self.jump_buffer - dt)
        if self.jump_buffer > 0 and self.coyote_timer > 0 and self.snare_timer <= 0:
            self.vy = self.JUMP_VEL
            self.grounded = False
            self.coyote_timer = 0.0
            self.jump_buffer = 0.0

        if self.vy > 0:
            ceil_hit = raycast(self.position + Vec3(0, 1.75, 0), Vec3(0, 1, 0), distance=self.vy * dt + 0.18, traverse_target=level_root)
            if ceil_hit.hit:
                self.vy = 0.0

        prev_y = self.y
        g = self.GRAVITY_UP if self.vy > 0 else self.GRAVITY_DOWN
        next_vy = max(-28.0, self.vy - g * dt)
        self.y += 0.5 * (self.vy + next_vy) * dt
        self.vy = next_vy

        if self.vy <= 0:
            best_gy = get_ground_y(self.x, self.z)
            probe_dist = max(0.85, (prev_y - self.y) + 0.80)
            ground_hit = raycast(Vec3(self.x, prev_y + 0.65, self.z), Vec3(0, -1, 0), distance=probe_dist, traverse_target=level_root)
            if ground_hit.hit:
                ry = ground_hit.world_point.y
                if ry <= prev_y + 0.65 and ry > best_gy:
                    best_gy = ry
            snap_tol = 0.24 if self.grounded else 0.06
            if self.y <= best_gy + snap_tol:
                self.y = best_gy
                self.vy = 0.0
                self.grounded = True
                self.coyote_timer = 0.12
            else:
                self.grounded = False
                self.coyote_timer = max(0.0, self.coyote_timer - dt)
        else:
            self.grounded = False
            self.coyote_timer = 0.0

        if self.jump_buffer > 0 and self.coyote_timer > 0 and self.snare_timer <= 0:
            self.vy = self.JUMP_VEL
            self.grounded = False
            self.coyote_timer = 0.0
            self.jump_buffer = 0.0

    def try_step_up(self, move_dir):
        if move_dir.length() < 0.01:
            return
        d = Vec3(move_dir.x, 0, move_dir.z).normalized()
        if raycast(self.position + Vec3(0, 0.25, 0), d, distance=0.72, traverse_target=level_root).hit:
            if not raycast(self.position + Vec3(0, 1.05, 0), d, distance=0.82, traverse_target=level_root).hit:
                down_ray = raycast(self.position + d * 0.65 + Vec3(0, 1.15, 0), Vec3(0, -1, 0), distance=1.15, traverse_target=level_root)
                if down_ray.hit and 0.04 < down_ray.world_point.y - self.y <= 0.85:
                    self.y = down_ray.world_point.y + 0.02
                    self.vy = max(0.0, self.vy)
                    self.grounded = True

    def move_horizontal_slide(self, dx, dz):
        if abs(dx) > 0.0001:
            dir_x = Vec3(1 if dx > 0 else -1, 0, 0)
            self.try_step_up(dir_x)
            if not raycast(self.position + Vec3(0, 0.35, 0), dir_x, distance=abs(dx) + 0.52, traverse_target=level_root).hit and not raycast(self.position + Vec3(0, 1.35, 0), dir_x, distance=abs(dx) + 0.52, traverse_target=level_root).hit:
                self.x += dx
        if abs(dz) > 0.0001:
            dir_z = Vec3(0, 0, 1 if dz > 0 else -1)
            self.try_step_up(dir_z)
            if not raycast(self.position + Vec3(0, 0.35, 0), dir_z, distance=abs(dz) + 0.52, traverse_target=level_root).hit and not raycast(self.position + Vec3(0, 1.35, 0), dir_z, distance=abs(dz) + 0.52, traverse_target=level_root).hit:
                self.z += dz

    def trigger_dash(self):
        if self.snare_timer > 0:
            show_banner('已被禁锢！无法冲刺！', color.magenta, 0.7)
            return
        if self.dash_cd_timer > 0 or self.dash_active_timer > 0:
            return
        move_input = Vec3(held_keys['d'] - held_keys['a'], 0, held_keys['w'] - held_keys['s'])
        fwd = Vec3(self.forward.x, 0, self.forward.z)
        rgt = Vec3(self.right.x, 0, self.right.z)
        fwd = fwd.normalized() if fwd.length() > 0.001 else Vec3(0, 0, 1)
        rgt = rgt.normalized() if rgt.length() > 0.001 else Vec3(1, 0, 0)
        d = (fwd * move_input.z + rgt * move_input.x).normalized() if move_input.length() > 0.1 else fwd
        lat = d.dot(rgt)
        if abs(lat) > 0.18:
            self.dash_roll_target = 9.5 * (1 if lat > 0 else -1)
        else:
            self.dash_tilt_sign *= -1
            self.dash_roll_target = 3.5 * self.dash_tilt_sign
        self.dash_dir = d
        self.dash_active_timer = self.dash_duration
        self.dash_cd_timer = self.dash_cd
        self.invuln_timer = 0.32
        camera.fov = max(camera.fov, 98)

    def apply_blind(self, duration=2.6):
        self.blind_timer = max(self.blind_timer, duration)
        blind_overlay.enabled = True
        blind_overlay.alpha = 0.92
        show_banner('被致盲魔法击中！', color.white, 1.4)

    def apply_snare(self, duration=1.6):
        self.snare_timer = max(self.snare_timer, duration)
        self.dash_active_timer = 0.0
        show_banner('已被禁锢！注意开火或举盾防御！', color.magenta, 1.5)

    def take_damage(self, amount, ignore_invuln=False, blockable=True):
        if state.game_over:
            return False
        if blockable and self.shield_raised and self.shield_cd_timer <= 0:
            self.shield_cd_timer = self.shield_cd
            self.shield_raised = False
            self.invuln_timer = max(self.invuln_timer, 0.25)
            self.add_shake(0.14, 0.045)
            block_flash.enabled = True
            block_flash.alpha = 0.38
            show_banner('圣盾格挡成功！（冷却 0.8秒）', color.cyan, 1.1)
            update_hud()
            return False
        if self.invuln_timer > 0 and not ignore_invuln:
            return False
        self.hp = max(0, self.hp - amount)
        if not ignore_invuln:
            self.invuln_timer = 0.42
        damage_flash.enabled = True
        damage_flash.alpha = 0.42
        self.add_shake(0.18, 0.055)
        update_hud()
        if self.hp <= 0:
            trigger_game_over()
        return True

    def update(self):
        if state.paused or state.settings_open or state.game_over:
            return
        dt = min(time.dt, 0.05)

        prev_cd = self.shield_cd_timer
        self.shield_cd_timer = max(0.0, self.shield_cd_timer - dt)
        if prev_cd > 0 and self.shield_cd_timer == 0 and self.active_slot == 'shield':
            update_hud()
        self.shield_bash_timer = max(0.0, self.shield_bash_timer - dt)
        self.snare_timer = max(0.0, self.snare_timer - dt)
        self.blind_timer = max(0.0, self.blind_timer - dt)

        if self.active_slot == 'shield':
            self.shield_raised = (mouse.right and self.shield_cd_timer <= 0)
            self.shield_core.color = color.cyan if self.shield_cd_timer <= 0 else color.dark_gray
            if self.shield_bash_timer > 0:
                t = math.sin((self.shield_bash_timer / 0.22) * math.pi)
                target_sp, target_sr = Vec3(-0.1, -0.15, 0.92 + t * 0.22), Vec3(10, 5, -10)
            elif self.shield_raised:
                target_sp, target_sr = Vec3(-0.02, -0.14, 0.56), Vec3(0, 0, 0)
            else:
                target_sp, target_sr = Vec3(-0.44, -0.26, 0.72), Vec3(5, 16, 0)
            self.shield_pivot.position = lerp(self.shield_pivot.position, target_sp, dt * 18)
            self.shield_pivot.rotation = lerp(self.shield_pivot.rotation, target_sr, dt * 18)
        else:
            self.shield_raised = False

        self.is_ads = (mouse.right and self.active_slot in GUN_CONFIGS and self.reload_timer <= 0 and self.dash_active_timer <= 0)
        is_sniper_ads = (self.is_ads and self.active_slot == 'sniper')
        scope_overlay.enabled = is_sniper_ads
        if self.active_slot in GUN_CONFIGS:
            self.gun_pivot.enabled = not is_sniper_ads

        self.spread_bloom = max(0.0, self.spread_bloom - dt * 0.14)
        if self.active_slot in GUN_CONFIGS:
            cfg = GUN_CONFIGS[self.active_slot]
            cur_sp = (cfg['ads_spread'] if self.is_ads else cfg['spread']) + self.spread_bloom
            target_cs = 0.006 + cur_sp * 0.14
        else:
            target_cs = 0.008
        self.cursor.scale = lerp(self.cursor.scale_x, target_cs, dt * 14)

        target_fov = 98 if self.dash_active_timer > 0 else (GUN_CONFIGS[self.active_slot]['ads_fov'] if self.is_ads else 90)
        camera.fov = lerp(camera.fov, target_fov, dt * 13)
        eff_sens = self.mouse_sens_val * clamp(camera.fov / 90.0, 0.25, 1.1)
        self.mouse_sensitivity = Vec2(eff_sens, eff_sens)

        if self.shake_timer > 0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            mag = self.shake_intensity * (self.shake_timer / 0.18)
            camera.position = Vec3(random.uniform(-mag, mag), random.uniform(-mag, mag), 0)
        else:
            camera.position = Vec3.zero
        camera.rotation_x = 0
        target_roll = self.dash_roll_target if self.dash_active_timer > 0 else (held_keys['d'] - held_keys['a']) * 1.8
        camera.rotation_z = lerp(camera.rotation_z, target_roll, dt * 11)

        if state.hitstop_timer > 0:
            return

        self.attack_timer = max(0.0, self.attack_timer - dt)
        self.dash_cd_timer = max(0.0, self.dash_cd_timer - dt)
        self.invuln_timer = max(0.0, self.invuln_timer - dt)
        self.hazard_tick = max(0.0, self.hazard_tick - dt)

        if self.reload_timer > 0:
            self.reload_timer -= dt
            if self.reload_timer <= 0:
                self.reload_timer = 0.0
                if self.active_slot in GUN_CONFIGS:
                    if self.magazines > 0:
                        self.magazines -= 1
                        self.ammo[self.active_slot] = self.get_max_mag(self.active_slot)
                    else:
                        show_banner('背包弹匣不足，换弹失败！', color.red, 1.5)
                update_hud()

        if self.searching_chest is not None:
            c = self.searching_chest
            if c.opened or c not in state.chests or distance(self.position, c.position) > 4.4:
                self.cancel_search('距离过远，搜索已中断！' if not c.opened else None)
            else:
                self.search_timer += dt
                ratio = clamp(self.search_timer / max(0.01, c.search_duration), 0.0, 1.0)
                search_ui_group.enabled = True
                search_bar_fill.scale_x = max(0.0001, 0.36 * ratio)
                search_text.text = f'正在搜索宝箱... {int(ratio * 100)}%'
                if self.search_timer >= c.search_duration:
                    self.searching_chest = None
                    self.search_timer = 0.0
                    search_ui_group.enabled = False
                    c.finish_search()

        if self.snare_timer > 0:
            self.speed = 0
            super().update()
        elif self.dash_active_timer > 0:
            self.dash_active_timer -= dt
            self.speed = 0
            super().update()
            self.move_horizontal_slide(self.dash_dir.x * self.dash_speed * dt, self.dash_dir.z * self.dash_speed * dt)
        else:
            spd = min(MAX_PLAYER_SPEED, self.base_speed)
            if self.is_ads or self.shield_raised:
                spd *= 0.62
            self.speed = spd
            super().update()
            move_in = Vec3(held_keys['d'] - held_keys['a'], 0, held_keys['w'] - held_keys['s'])
            if move_in.length() > 0.1:
                fwd_f = Vec3(self.forward.x, 0, self.forward.z).normalized()
                rgt_f = Vec3(self.right.x, 0, self.right.z).normalized()
                self.try_step_up(fwd_f * move_in.z + rgt_f * move_in.x)

        self.update_vertical(dt)

        burned = any(abs(self.x - hx) < hw and abs(self.z - hz) < hd and self.y < hy_top + 0.55 for hx, hz, hy_top, hw, hd in state.hazards)
        if not burned:
            burned = any(dz.active_hazard and abs(self.x - dz.x) < dz.half_s and abs(self.z - dz.z) < dz.half_s and self.y < dz.y + 0.55 for dz in state.dynamic_zones)
        if burned:
            self.hazard_out_timer = 0.0
            if self.hazard_tick <= 0:
                pct = 0.01 + 0.03 * self.hazard_stacks
                trap_dmg = max(1, int(round(self.max_hp * pct)))
                self.take_damage(trap_dmg, ignore_invuln=True, blockable=False)
                self.hazard_stacks += 1
                self.hazard_tick = 0.50
                show_banner(f'岩浆灼烧 -{trap_dmg}（{int(round(pct * 100))}%生命上限，第{self.hazard_stacks}层）！快离开！', color.orange, 0.85)
        else:
            self.hazard_out_timer += dt
            if self.hazard_out_timer >= 0.45:
                self.hazard_stacks = 0

        if self.swing_timer > 0:
            self.swing_timer = max(0.0, self.swing_timer - dt)
            p = 1.0 - (self.swing_timer / self.swing_duration)
            s = self.combo_side
            if p < 0.20:
                t = p / 0.20
                self.sword_pivot.position = Vec3(0.56 * s + 0.18 * s * t, -0.36 + 0.20 * t, 0.85 - 0.12 * t)
                self.sword_pivot.rotation = Vec3(12 - 35 * t, -18 * s - 22 * s * t, 12 * s - 32 * s * t)
                self.slash_arc.enabled = False
            elif p < 0.52:
                t = (p - 0.20) / 0.32
                ease = 1.0 - (1.0 - t) ** 3
                self.sword_pivot.position = Vec3(lerp(0.74 * s, -0.62 * s, ease), lerp(-0.16, -0.44, ease), lerp(0.73, 1.05, math.sin(t * math.pi)))
                self.sword_pivot.rotation = Vec3(lerp(-23, 72, ease), lerp(-40 * s, 95 * s, ease), lerp(-20 * s, 88 * s, ease))
                self.slash_arc.enabled = True
                self.slash_arc.rotation_z = -28 * s
                self.slash_arc.x = lerp(0.25 * s, -0.25 * s, ease)
                self.slash_arc.alpha = 0.65 * (1.0 - t * 0.6)
            else:
                t = (p - 0.52) / 0.48
                ease = t * t * (3 - 2 * t)
                self.sword_pivot.position = Vec3(lerp(-0.62 * s, 0.56, ease), lerp(-0.44, -0.36, ease), lerp(0.80, 0.85, ease))
                self.sword_pivot.rotation = Vec3(lerp(72, 12, ease), lerp(95 * s, -18, ease), lerp(88 * s, 12, ease))
                self.slash_arc.enabled = False
        else:
            self.sword_pivot.position = Vec3(0.56, -0.36, 0.85)
            self.sword_pivot.rotation = Vec3(12, -18, 12)
            self.slash_arc.enabled = False

        if self.active_slot in GUN_CONFIGS:
            self.gun_recoil = max(0.0, lerp(self.gun_recoil, 0.0, dt * 16))
            if self.reload_timer > 0:
                rel_sin = math.sin((self.reload_timer / max(0.01, self.reload_total)) * math.pi)
                t_pos, t_rx, t_rz = Vec3(0.32, -0.58 - rel_sin * 0.15, 0.68), 38 * rel_sin, -25 * rel_sin
            elif self.is_ads:
                t_pos, t_rx, t_rz = Vec3(0.0, -0.22 + self.gun_recoil * 0.10, 0.60 - self.gun_recoil * 0.45), -self.gun_recoil * 32, 0
            else:
                t_pos, t_rx, t_rz = Vec3(0.45, -0.32 + self.gun_recoil * 0.14, 0.78 - self.gun_recoil * 0.55), -self.gun_recoil * 45, 0
            self.gun_pivot.position = lerp(self.gun_pivot.position, t_pos, dt * 18)
            self.gun_pivot.rotation_x = lerp(self.gun_pivot.rotation_x, t_rx, dt * 18)
            self.gun_pivot.rotation_z = lerp(self.gun_pivot.rotation_z, t_rz, dt * 18)
            if self.active_slot == 'minigun' and self.reload_timer <= 0 and (mouse.left or self.attack_timer > 0):
                self.minigun_barrels.rotation_z += 950 * dt

        if self.muzzle_timer > 0:
            self.muzzle_timer -= dt
            if self.muzzle_timer <= 0:
                self.muzzle_flash.enabled = False


# ================= 2. 投射物与轻量特效 =================
class Spark(Entity):
    def __init__(self, pos, col, size=0.18, life=0.20):
        super().__init__(model='cube', position=pos, color=col, scale=size)
        self.life = life
        self.vel = Vec3(random.uniform(-4, 4), random.uniform(1.5, 5.0), random.uniform(-4, 4))
        state.sparks.append(self)

    def update_spark(self, dt):
        self.life -= dt
        self.position += self.vel * dt
        self.scale *= 0.92
        return self.life > 0


def spawn_sparks(pos, col, count=4):
    if len(state.sparks) >= 16:
        return
    for _ in range(min(count, 16 - len(state.sparks))):
        Spark(pos, col)


class Projectile(Entity):
    def __init__(self, pos, direction, damage, speed=32, col=color.cyan, is_enemy=False, pierce=False, scale_val=0.24, is_homing=False, is_blind=False, life=None):
        super().__init__(model='cube', position=pos, color=col, scale=scale_val * 0.95)
        self.direction = direction.normalized() if direction.length() > 0.001 else Vec3(0, 0, 1)
        self.damage = damage
        self.speed = speed
        self.is_enemy = is_enemy
        self.pierce = pierce
        self.is_homing = is_homing
        self.is_blind = is_blind
        self.hit_ids = set()
        self.life = life if life is not None else (4.0 if is_homing else 2.6)
        if is_enemy:
            if len(state.enemy_projectiles) >= 150:
                oldest = state.enemy_projectiles.pop(0)
                kill_entity_safe(oldest)
            state.enemy_projectiles.append(self)
        else:
            state.projectiles.append(self)

    def step(self, dt):
        self.life -= dt
        if self.life <= 0:
            return False
        if self.is_enemy and self.is_homing:
            td = (player.position + Vec3(0, 1.1, 0)) - self.position
            if td.length() > 0.1:
                self.direction = lerp(self.direction, td.normalized(), dt * 3.0).normalized()

        old_pos = Vec3(self.position)
        step_dist = self.speed * dt
        end_pos = old_pos + self.direction * step_dist
        hit_world = check_projectile_segment_world(old_pos, end_pos) if step_dist > 0.001 else None
        if hit_world is not None:
            end_pos = hit_world

        if not self.is_enemy:
            for idol in list(state.seraph_idols):
                if idol.alive and segment_point_dist(old_pos, end_pos, idol.hit_pos) <= idol.hit_radius:
                    idol.take_damage(self.damage)
                    trigger_hitmarker(is_headshot=False)
                    spawn_sparks(idol.hit_pos, color.cyan, 4)
                    if not self.pierce:
                        return False
            if state.weakness_lamp is not None and state.weakness_lamp.alive:
                wl = state.weakness_lamp
                if segment_point_dist(old_pos, end_pos, wl.position) <= wl.hit_radius:
                    wl.on_shot()
                    trigger_hitmarker(is_headshot=False)
                    spawn_sparks(wl.position, wl.current_color(), 5)
                    return False

            candidates = sorted([e for e in state.enemies if e.alive and id(e) not in self.hit_ids], key=lambda e: distance(old_pos, e.position))
            for e in candidates:
                head_c = e.position + Vec3(0, e.head_height, 0)
                body_c = e.position + Vec3(0, e.hit_height, 0)
                hit_head = segment_point_dist(old_pos, end_pos, head_c) <= e.head_radius + 0.16
                hit_body = segment_point_dist(old_pos, end_pos, body_c) <= e.hit_radius + 0.28
                if hit_head or hit_body:
                    self.hit_ids.add(id(e))
                    if getattr(e, 'has_riot_shield', False):
                        tb = old_pos - e.position
                        tb.y = 0
                        if tb.length() > 0.01 and e.forward.dot(tb.normalized()) > 0.15:
                            spawn_sparks(body_c + e.forward * 0.5, color.cyan, 3)
                            show_banner('正面防弹盾免疫子弹！请用大剑或绕后！', color.azure, 0.9)
                            return False
                    dmg = int(self.damage * 2.0) if hit_head else self.damage
                    if getattr(e, 'is_armored', False):
                        dmg = int(dmg * (0.65 if hit_head else 0.25))
                        if not hit_head:
                            show_banner('重甲减伤！请用近战大剑破甲！', color.light_gray, 0.8)
                    e.take_damage(max(1, dmg), knockback_dir=self.direction)
                    trigger_hitmarker(is_headshot=hit_head)
                    if hit_head:
                        player.add_shake(0.08, 0.025)
                        spawn_sparks(head_c, color.red, 4)
                    else:
                        spawn_sparks(body_c, self.color, 3)
                    if not self.pierce:
                        return False
        else:
            pc = player.position + Vec3(0, 1.0, 0)
            if segment_point_dist(old_pos, end_pos, pc) <= 0.80:
                was_hit = player.take_damage(self.damage)
                if was_hit and self.is_blind:
                    player.apply_blind(2.6)
                spawn_sparks(pc, color.white if self.is_blind else color.red, 3)
                return False

        if hit_world is not None:
            spawn_sparks(hit_world, self.color, 2)
            return False
        self.position = end_pos
        return True


def build_ring_mesh(segments=20, inner_r=0.88, outer_r=1.0, height=0.38):
    verts, tris = [], []
    for i in range(segments):
        a0, a1 = math.radians(i * 360 / segments), math.radians((i + 1) * 360 / segments)
        c0, s0, c1, s1 = math.cos(a0), math.sin(a0), math.cos(a1), math.sin(a1)
        b = len(verts)
        verts.extend([
            Vec3(c0 * inner_r, 0, s0 * inner_r), Vec3(c0 * outer_r, 0, s0 * outer_r),
            Vec3(c1 * outer_r, 0, s1 * outer_r), Vec3(c1 * inner_r, 0, s1 * inner_r),
            Vec3(c0 * inner_r, height, s0 * inner_r), Vec3(c0 * outer_r, height, s0 * outer_r),
            Vec3(c1 * outer_r, height, s1 * outer_r), Vec3(c1 * inner_r, height, s1 * inner_r),
        ])
        tris.extend([(b+4, b+5, b+6), (b+4, b+6, b+7), (b+1, b+5, b+6), (b+1, b+6, b+2), (b+0, b+3, b+7), (b+0, b+7, b+4)])
    return Mesh(vertices=verts, triangles=tris, mode='triangle')


class Shockwave(Entity):
    def __init__(self, center_pos, max_radius=46.0, speed=19.0, damage=26):
        gy = get_ground_y(center_pos.x, center_pos.z)
        super().__init__(model=build_ring_mesh(), color=color.orange, position=Vec3(center_pos.x, gy + 0.08, center_pos.z), scale=(2.0, 1.0, 2.0))
        self.radius = 2.0
        self.max_radius = max_radius
        self.speed = speed
        self.damage = damage
        self.hit_player = False
        state.shockwaves.append(self)

    def step(self, dt):
        self.radius += self.speed * dt
        if self.radius >= self.max_radius:
            return False
        self.scale = Vec3(self.radius, 1.0, self.radius)
        if not self.hit_player and abs(math.hypot(player.x - self.x, player.z - self.z) - self.radius) < 1.25 and abs(player.y - self.y) < 1.35:
            self.hit_player = True
            player.take_damage(self.damage)
        return True


class OrbitalStrike(Entity):
    def __init__(self, pos, damage=32, delay=1.25):
        super().__init__(position=Vec3(pos.x, get_ground_y(pos.x, pos.z) + 0.06, pos.z))
        self.damage = damage
        self.timer = delay
        self.erupted = False
        self.eruption_life = 0.45
        self.marker = Entity(parent=self, model='quad', rotation_x=90, color=color.red, scale=(5.2, 5.2))
        self.marker.alpha = 0.55
        self.pillar = Entity(parent=self, model='cube', color=color.orange, scale=(3.4, 15.0, 3.4), position=(0, 7.5, 0), enabled=False)
        state.orbital_strikes.append(self)

    def step(self, dt):
        if not self.erupted:
            self.timer -= dt
            self.marker.alpha = 0.35 + 0.45 * abs(math.sin(time.time() * 14))
            if self.timer <= 0:
                self.erupted = True
                self.pillar.enabled = True
                player.add_shake(0.16, 0.05)
                spawn_sparks(self.position + Vec3(0, 1.0, 0), color.orange, 5)
                if math.hypot(player.x - self.x, player.z - self.z) < 2.7:
                    player.take_damage(self.damage)
        else:
            self.eruption_life -= dt
            self.pillar.scale_x *= 0.94
            self.pillar.scale_z *= 0.94
            if self.eruption_life <= 0:
                return False
        return True


class DynamicFloorZone(Entity):
    def __init__(self, pos, size=6.0):
        super().__init__(position=Vec3(pos.x, get_ground_y(pos.x, pos.z) + 0.05, pos.z))
        self.half_s = size * 0.48
        self.warn_timer = 1.45
        self.active_hazard = False
        self.hazard_timer = 2.4
        self.tile = Entity(parent=self, model='quad', rotation_x=90, color=color.yellow, scale=(size, size))
        self.tile.alpha = 0.45
        state.dynamic_zones.append(self)

    def step(self, dt):
        if not self.active_hazard:
            self.warn_timer -= dt
            self.tile.alpha = 0.25 + 0.5 * abs(math.sin(time.time() * 12))
            if self.warn_timer <= 0:
                self.active_hazard = True
                self.tile.color = color.orange
                self.tile.alpha = 0.80
        else:
            self.hazard_timer -= dt
            if self.hazard_timer <= 0:
                return False
        return True


# ================= 3. 铁闸门 =================
class DungeonDoor(Entity):
    def __init__(self, grid_x, grid_z, along_x):
        wx, wz = grid_x * CELL_SIZE, grid_z * CELL_SIZE
        super().__init__(position=Vec3(wx, 0, wz))
        self.grid_x = grid_x
        self.grid_z = grid_z
        self.is_open = False
        self.locked = False
        self.along_x = along_x
        slab_s = (0.55, WALL_HEIGHT, CELL_SIZE - 0.1) if along_x else (CELL_SIZE - 0.1, WALL_HEIGHT, 0.55)
        bar_s = (0.75, 0.35, CELL_SIZE * 0.65) if along_x else (CELL_SIZE * 0.65, 0.35, 0.75)
        self.panel = Entity(parent=level_root, model='cube', texture='brick', color=color.rgb32(96, 68, 46), scale=slab_s, position=(wx, WALL_HEIGHT * 0.5, wz), collider='box')
        self.status_bar = Entity(parent=self.panel, model='cube', color=color.orange, scale=(bar_s[0] / slab_s[0], bar_s[1] / slab_s[1], bar_s[2] / slab_s[2]), position=(0, 0.05, 0))
        state.doors.append(self)

    def lock_shut(self):
        self.locked = True
        self.is_open = False
        self.panel.collision = True
        self.panel.animate_y(WALL_HEIGHT * 0.5, duration=0.18)
        self.status_bar.color = color.red

    def toggle(self):
        if self.locked:
            show_banner('BOSS 战已锁死大门，无法返回商店！', color.red, 1.4)
            return
        if self.is_open:
            if math.hypot(player.x - self.x, player.z - self.z) < 1.35:
                show_banner('请先离开门框范围再关门！', color.yellow, 1.0)
                return
            self.is_open = False
            self.panel.collision = True
            self.panel.animate_y(WALL_HEIGHT * 0.5, duration=0.22)
            self.status_bar.color = color.orange
        else:
            self.is_open = True
            self.panel.collision = False
            self.panel.animate_y(WALL_HEIGHT * 1.48, duration=0.25)
            self.status_bar.color = color.cyan


# ================= 4. 进化小怪（合批轻量精细建模）& 三大独立技能组 BOSS =================
_BOX_FACES = (
    ((0, 0, 1), ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)), 0.98),
    ((0, 0, -1), ((1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)), 0.82),
    ((1, 0, 0), ((1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)), 0.90),
    ((-1, 0, 0), ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)), 0.90),
    ((0, 1, 0), ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)), 1.06),
    ((0, -1, 0), ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)), 0.72),
)


def _rot_pt(x, y, z, rx, ry, rz):
    if rx:
        a = math.radians(rx)
        ca, sa = math.cos(a), math.sin(a)
        y, z = y * ca - z * sa, y * sa + z * ca
    if ry:
        a = math.radians(ry)
        ca, sa = math.cos(a), math.sin(a)
        x, z = x * ca + z * sa, -x * sa + z * ca
    if rz:
        a = math.radians(rz)
        ca, sa = math.cos(a), math.sin(a)
        x, y = x * ca - y * sa, x * sa + y * ca
    return x, y, z


def build_voxel_mesh(parts):
    verts, tris, norms, cols = [], [], [], []
    for p in parts:
        cx, cy, cz, sx, sy, sz, col = p[:7]
        rx, ry, rz = p[7:10] if len(p) >= 10 else (0.0, 0.0, 0.0)
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        cr = getattr(col, 'r', col[0] if isinstance(col, (tuple, list)) else 1.0)
        cg = getattr(col, 'g', col[1] if isinstance(col, (tuple, list)) else 1.0)
        cb = getattr(col, 'b', col[2] if isinstance(col, (tuple, list)) else 1.0)
        for normal, corners, shade in _BOX_FACES:
            nx, ny, nz = _rot_pt(normal[0], normal[1], normal[2], rx, ry, rz)
            fcol = Color(clamp(cr * shade, 0.0, 1.0), clamp(cg * shade, 0.0, 1.0), clamp(cb * shade, 0.0, 1.0), 1.0)
            b = len(verts)
            pts = []
            for ox, oy, oz in corners:
                px, py, pz = _rot_pt(ox * hx, oy * hy, oz * hz, rx, ry, rz)
                pts.append((cx + px, cy + py, cz + pz))
                verts.append(Vec3(cx + px, cy + py, cz + pz))
                norms.append(Vec3(nx, ny, nz))
                cols.append(fcol)
            u = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1], pts[1][2] - pts[0][2])
            v = (pts[2][0] - pts[0][0], pts[2][1] - pts[0][1], pts[2][2] - pts[0][2])
            dot = (u[1] * v[2] - u[2] * v[1]) * nx + (u[2] * v[0] - u[0] * v[2]) * ny + (u[0] * v[1] - u[1] * v[0]) * nz
            if dot > 0:
                tris.extend([(b, b + 2, b + 1), (b, b + 3, b + 2)])
            else:
                tris.extend([(b, b + 1, b + 2), (b, b + 2, b + 3)])
    return Mesh(vertices=verts, triangles=tris, normals=norms, colors=cols, mode='triangle')


class Enemy(Entity):
    def __init__(self, pos, kind='skeleton', room_id=None):
        super().__init__(position=Vec3(pos.x, get_ground_y(pos.x, pos.z), pos.z))
        self.kind = kind
        self.room_id = room_id
        self.alive = True
        self.flash_timer = 0.0
        self.los_timer = random.uniform(0.0, 0.35)
        self.has_los = state.is_boss_floor
        self.aggro = state.is_boss_floor or (state.floor >= 5)
        self.has_riot_shield = False
        self.is_armored = False
        self.move_radius = 0.72
        self.steer_sign = random.choice((-1, 1))
        self.steer_lock_timer = 0.0
        self.anim_phase = random.uniform(0.0, math.pi * 2)
        self.is_moving = False
        self.leg_l = self.leg_r = self.arm_l = self.arm_r = self.head_ent = self.float_emblem = None
        self.flash_parts = []

        fs = state.floor - 1
        evo = state.bosses_killed
        hp_scale = 1.0 + 0.24 * fs + 0.045 * (fs ** 2)
        dmg_scale = 1.0 + 0.14 * fs + 0.012 * (fs ** 2)
        spd_bonus = min(2.6, fs * 0.22)
        self.cd_mult = max(0.42, 1.0 - fs * 0.045)
        self.proj_speed_bonus = min(14.0, fs * 0.90)
        self.attack_cd = random.uniform(0.25, 0.85) * self.cd_mult
        self.heal_cd = random.uniform(1.5, 3.0)

        def reg(ent, col):
            self.flash_parts.append((ent, col))
            return ent

        if kind == 'skeleton':
            self.max_hp = int(round(72 * hp_scale))
            self.speed = min(8.4, 4.9 + spd_bonus)
            self.damage = int(round(14 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 0.85, 0.95, 1.92, 0.44
            self.base_color = color.rgb32(175, 48, 52)
            bone = color.rgb32(228, 220, 202)
            dark_iron = color.rgb32(62, 66, 76)
            self.leg_l = reg(Entity(parent=self, model='cube', color=bone, scale=(0.18, 0.72, 0.18), position=(-0.20, 0.36, 0)), bone)
            self.leg_r = reg(Entity(parent=self, model='cube', color=bone, scale=(0.18, 0.72, 0.18), position=(0.20, 0.36, 0)), bone)
            self.body = reg(Entity(parent=self, model='cube', color=self.base_color, scale=(0.68, 0.86, 0.42), position=(0, 1.15, 0)), self.base_color)
            Entity(parent=self, model=build_voxel_mesh([
                (0, 0.95, 0, 0.74, 0.08, 0.46, bone),
                (0, 1.15, 0, 0.74, 0.08, 0.46, bone),
                (0, 1.35, 0, 0.74, 0.08, 0.46, bone),
                (0, 1.48, 0, 0.94, 0.18, 0.44, dark_iron),
            ]))
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.52, 0.50, 0.52, color.white),
                (0, -0.22, 0.14, 0.38, 0.16, 0.18, color.rgb32(90, 82, 74)),
                (-0.12, 0.05, 0.25, 0.13, 0.08, 0.08, color.yellow),
                (0.12, 0.05, 0.25, 0.13, 0.08, 0.08, color.yellow),
            ]), color=bone, position=(0, 1.90, 0)), bone)
            self.arm_l = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.26, 0.08, 0.16, 0.65, 0.16, bone),
                (-0.08, -0.45, 0.24, 0.10, 0.46, 0.46, dark_iron),
            ]), position=(-0.48, 1.45, 0))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.24, 0.12, 0.16, 0.65, 0.16, bone),
                (0, -0.48, 0.32, 0.22, 0.08, 0.12, color.gold),
                (0, -0.46, 0.72, 0.08, 0.14, 0.85, color.rgb32(195, 205, 220)),
            ]), position=(0.48, 1.45, 0))
        elif kind == 'riot_shield':
            self.has_riot_shield = True
            self.max_hp = int(round((112 + evo * 22) * hp_scale))
            self.speed = min(6.8, 4.3 + spd_bonus * 0.7)
            self.damage = int(round(17 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 0.95, 1.0, 1.98, 0.45
            self.base_color = color.rgb32(42, 74, 134)
            steel = color.rgb32(130, 145, 170)
            helm = color.rgb32(60, 72, 95)
            self.leg_l = reg(Entity(parent=self, model='cube', color=steel, scale=(0.24, 0.74, 0.26), position=(-0.24, 0.37, 0)), steel)
            self.leg_r = reg(Entity(parent=self, model='cube', color=steel, scale=(0.24, 0.74, 0.26), position=(0.24, 0.37, 0)), steel)
            self.body = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 1.18, 0, 0.90, 0.96, 0.64, color.white),
                (0, 1.50, 0, 1.18, 0.34, 0.72, color.rgb32(215, 220, 230)),
            ]), color=self.base_color), self.base_color)
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.56, 0.56, 0.58, color.white),
                (0, 0.04, 0.28, 0.42, 0.12, 0.10, color.cyan),
            ]), color=helm, position=(0, 1.96, 0)), helm)
            self.arm_l = Entity(parent=self, model=build_voxel_mesh([
                (0.38, -0.22, 0.14, 1.32, 1.88, 0.14, color.rgb32(28, 52, 102)),
                (0.38, 0.58, 0.14, 1.38, 0.14, 0.18, color.gold),
                (0.38, -0.98, 0.14, 1.38, 0.14, 0.18, color.gold),
                (0.38, 0.24, 0.15, 0.46, 0.26, 0.18, color.cyan),
            ]), position=(-0.38, 1.26, 0.45))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.24, 0.10, 0.22, 0.62, 0.22, self.base_color),
                (0, -0.44, 0.42, 0.12, 0.12, 0.68, color.cyan),
            ]), position=(0.58, 1.44, 0))
        elif kind == 'armored':
            self.is_armored = True
            self.max_hp = int(round((124 + evo * 26) * hp_scale))
            self.speed = min(7.2, 4.7 + spd_bonus * 0.75)
            self.damage = int(round(18 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 0.98, 1.02, 2.02, 0.46
            self.base_color = color.rgb32(74, 82, 96)
            plate = color.rgb32(138, 148, 166)
            helm = color.rgb32(48, 54, 66)
            self.leg_l = reg(Entity(parent=self, model='cube', color=self.base_color, scale=(0.30, 0.76, 0.32), position=(-0.28, 0.38, 0)), self.base_color)
            self.leg_r = reg(Entity(parent=self, model='cube', color=self.base_color, scale=(0.30, 0.76, 0.32), position=(0.28, 0.38, 0)), self.base_color)
            self.body = reg(Entity(parent=self, model='cube', color=self.base_color, scale=(1.04, 1.02, 0.78), position=(0, 1.24, 0)), self.base_color)
            Entity(parent=self, model=build_voxel_mesh([
                (0, 1.32, 0, 0.82, 0.56, 0.86, plate),
                (-0.68, 1.62, 0, 0.44, 0.42, 0.56, plate, 0, 0, 16),
                (0.68, 1.62, 0, 0.44, 0.42, 0.56, plate, 0, 0, -16),
            ]))
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.62, 0.60, 0.62, color.white),
                (0, 0.03, 0.30, 0.42, 0.10, 0.10, color.orange),
                (0, 0.33, -0.03, 0.12, 0.26, 0.44, color.red),
            ]), color=helm, position=(0, 2.02, 0)), helm)
            self.arm_l = Entity(parent=self, model='cube', color=plate, scale=(0.24, 0.68, 0.24), position=(-0.66, 1.22, 0))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.26, 0.10, 0.24, 0.68, 0.24, plate),
                (0, -0.46, 0.48, 0.10, 0.10, 1.15, color.rgb32(85, 58, 38)),
                (0, -0.46, 0.94, 0.08, 0.46, 0.34, color.rgb32(185, 195, 210)),
            ]), position=(0.66, 1.50, 0))
        elif kind == 'mage':
            self.max_hp = int(round(62 * hp_scale))
            self.speed = min(6.0, 3.7 + spd_bonus * 0.6)
            self.damage = int(round(16 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 0.85, 1.0, 2.08, 0.42
            self.base_color = color.rgb32(110, 42, 165)
            trim = color.rgb32(205, 140, 45)
            robe = color.rgb32(62, 22, 98)
            hood = color.rgb32(42, 18, 68)
            self.body = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0.44, 0, 0.94, 0.84, 0.94, color.rgb32(180, 175, 195)),
                (0, 1.24, 0, 0.74, 0.92, 0.72, color.white),
                (0, 1.62, 0, 0.86, 0.18, 0.80, trim),
            ]), color=self.base_color), self.base_color)
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.54, 0.56, 0.56, color.white),
                (0, 0.31, -0.03, 0.40, 0.28, 0.38, self.base_color),
                (-0.10, 0.02, 0.27, 0.13, 0.08, 0.07, color.magenta),
                (0.10, 0.02, 0.27, 0.13, 0.08, 0.07, color.magenta),
            ]), color=hood, position=(0, 2.04, 0)), hood)
            self.arm_l = Entity(parent=self, model='cube', color=self.base_color, scale=(0.20, 0.58, 0.22), position=(-0.50, 1.24, 0.08))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.22, 0.12, 0.20, 0.58, 0.22, self.base_color),
                (0.06, -0.10, 0.34, 0.09, 1.85, 0.09, color.rgb32(82, 52, 34)),
                (0.06, 0.96, 0.34, 0.26, 0.26, 0.26, color.magenta, 30, 45, 0),
            ]), position=(0.52, 1.46, 0))
        elif kind == 'blind_mage':
            self.max_hp = int(round(70 * hp_scale))
            self.speed = min(6.2, 3.9 + spd_bonus * 0.6)
            self.damage = int(round(13 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 0.85, 1.0, 2.10, 0.44
            self.base_color = color.rgb32(185, 192, 228)
            self.body = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0.45, 0, 0.94, 0.86, 0.94, color.rgb32(200, 205, 225)),
                (0, 1.28, 0, 0.76, 0.95, 0.74, color.white),
                (0, 1.28, 0, 0.24, 0.96, 0.80, color.gold),
            ]), color=self.base_color), self.base_color)
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.52, 0.54, 0.52, color.white),
                (0, 0.05, 0, 0.58, 0.12, 0.58, color.gold),
            ]), color=color.white, position=(0, 2.08, 0)), color.white)
            self.float_emblem = Entity(parent=self, model='cube', color=color.white, scale=(0.34, 0.34, 0.34), position=(0, 2.66, 0), rotation=(30, 45, 30))
            self.arm_l = Entity(parent=self, model='cube', color=self.base_color, scale=(0.20, 0.58, 0.22), position=(-0.50, 1.26, 0.08))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.22, 0.12, 0.20, 0.58, 0.22, self.base_color),
                (0.06, -0.05, 0.34, 0.08, 1.95, 0.08, color.gold),
                (0.06, 1.04, 0.34, 0.26, 0.26, 0.26, color.cyan, 30, 45, 0),
            ]), position=(0.52, 1.48, 0))
        elif kind == 'healer':
            self.max_hp = int(round(86 * hp_scale))
            self.speed = min(6.0, 3.8 + spd_bonus * 0.55)
            self.damage = int(round(12 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 0.88, 1.0, 2.08, 0.44
            self.base_color = color.rgb32(28, 132, 70)
            hood = color.rgb32(20, 96, 52)
            self.body = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0.45, 0, 0.96, 0.86, 0.96, color.rgb32(180, 195, 185)),
                (0, 1.28, 0, 0.78, 0.94, 0.76, color.white),
                (0, 1.65, 0, 0.86, 0.20, 0.82, color.gold),
            ]), color=self.base_color), self.base_color)
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.54, 0.54, 0.54, color.white),
                (0, 0.02, 0.26, 0.32, 0.10, 0.08, color.lime),
            ]), color=hood, position=(0, 2.06, 0)), hood)
            self.float_emblem = Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.56, 0.14, 0.14, color.lime),
                (0, 0, 0, 0.14, 0.56, 0.14, color.lime),
            ]), position=(0, 2.68, 0))
            self.arm_l = Entity(parent=self, model='cube', color=self.base_color, scale=(0.20, 0.58, 0.22), position=(-0.50, 1.26, 0.08))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.22, 0.12, 0.20, 0.58, 0.22, self.base_color),
                (0.06, -0.08, 0.34, 0.09, 1.85, 0.09, color.gold),
                (0.06, 0.98, 0.34, 0.26, 0.26, 0.26, color.lime, 30, 45, 0),
            ]), position=(0.52, 1.48, 0))
        else:
            self.max_hp = int(round(180 * hp_scale))
            self.speed = min(6.4, 4.1 + spd_bonus * 0.6)
            self.damage = int(round(20 * dmg_scale))
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 1.25, 1.3, 2.62, 0.58
            self.move_radius = 1.0
            self.base_color = color.rgb32(175, 110, 20)
            bronze = color.rgb32(125, 76, 18)
            iron = color.rgb32(55, 58, 68)
            self.leg_l = reg(Entity(parent=self, model='cube', color=iron, scale=(0.40, 0.96, 0.42), position=(-0.38, 0.48, 0)), iron)
            self.leg_r = reg(Entity(parent=self, model='cube', color=iron, scale=(0.40, 0.96, 0.42), position=(0.38, 0.48, 0)), iron)
            self.body = reg(Entity(parent=self, model='cube', color=self.base_color, scale=(1.36, 1.26, 1.02), position=(0, 1.56, 0)), self.base_color)
            Entity(parent=self, model=build_voxel_mesh([
                (0, 1.62, 0.05, 0.56, 0.56, 1.08, color.orange),
                (-0.88, 2.08, 0, 0.64, 0.56, 0.72, bronze, 0, 0, 18),
                (0.88, 2.08, 0, 0.64, 0.56, 0.72, bronze, 0, 0, -18),
            ]))
            self.head_ent = reg(Entity(parent=self, model=build_voxel_mesh([
                (0, 0, 0, 0.78, 0.74, 0.78, color.white),
                (0, 0.04, 0.37, 0.58, 0.14, 0.12, color.cyan),
                (-0.38, 0.36, 0, 0.14, 0.44, 0.14, color.gold, 0, 0, 24),
                (0.38, 0.36, 0, 0.14, 0.44, 0.14, color.gold, 0, 0, -24),
            ]), color=iron, position=(0, 2.60, 0)), iron)
            self.arm_l = Entity(parent=self, model='cube', color=bronze, scale=(0.32, 0.88, 0.34), position=(-0.86, 1.54, 0.12))
            self.arm_r = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.36, 0.16, 0.32, 0.88, 0.34, bronze),
                (0, -0.66, 0.75, 0.14, 0.14, 2.05, iron),
                (0, -0.66, 1.48, 0.12, 0.78, 0.58, color.red),
            ]), position=(0.88, 1.92, 0))

        self.hp = self.max_hp
        hp_y = 3.15 if kind in ('healer', 'blind_mage') else (3.55 if kind == 'warden' else 2.65)
        self.hp_bg = Entity(parent=self, model='quad', color=color.dark_gray, scale=(1.2, 0.14), position=(0, hp_y, 0), billboard=True)
        self.hp_bar = Entity(parent=self.hp_bg, model='quad', color=color.lime, scale=(1.0, 0.8), position=(0, 0, -0.01))
        state.enemies.append(self)

    def refresh_hp_bar(self):
        ratio = clamp(self.hp / max(1, self.max_hp), 0.0, 1.0)
        self.hp_bar.scale_x = max(0.001, ratio)
        self.hp_bar.x = -(1.0 - ratio) * 0.5

    def take_damage(self, amount, knockback_dir=None):
        if not self.alive:
            return
        self.hp -= amount
        self.aggro = True
        for ent, _ in self.flash_parts:
            ent.color = color.white
        self.flash_timer = 0.09
        if knockback_dir is not None:
            kb = Vec3(knockback_dir.x, 0, knockback_dir.z)
            if kb.length() > 0.01:
                kb_dist = 0.40 if self.kind in ('warden', 'riot_shield', 'armored') else 0.95
                kb_n = kb.normalized()
                for _ in range(2):
                    move_enemy_safe(self, kb_n.x * kb_dist * 0.5, kb_n.z * kb_dist * 0.5)
        self.refresh_hp_bar()
        if self.hp <= 0:
            self.die()

    def die(self):
        if not self.alive:
            return
        self.alive = False
        if self in state.enemies:
            state.enemies.remove(self)
        spawn_sparks(self.position + Vec3(0, 1.0, 0), self.base_color, 4)
        coins_n = 6 if self.kind == 'warden' else (5 if self.kind == 'healer' else random.randint(2, 3))
        if len(state.coins) < 45:
            for _ in range(coins_n):
                GoldCoin(self.position + Vec3(random.uniform(-0.8, 0.8), 0.5, random.uniform(-0.8, 0.8)), value=random.randint(10, 16))
        else:
            player.gold += coins_n * 12
        r_id = self.room_id
        kill_entity_safe(self)
        check_room_clear(r_id)
        check_portal_unlock()
        update_hud()

    def step(self, dt):
        if not self.alive:
            return
        if self.flash_timer > 0:
            self.flash_timer -= dt
            if self.flash_timer <= 0:
                for ent, orig_col in self.flash_parts:
                    ent.color = orig_col

        self.y = lerp(self.y, get_ground_y(self.x, self.z), min(1.0, dt * 15))
        self.attack_cd = max(0.0, self.attack_cd - dt)
        to_p = player.position - self.position
        to_pf = Vec3(to_p.x, 0, to_p.z)
        dist = to_pf.length()
        if dist > 95:
            self.is_moving = False
            self.hp_bg.enabled = (self.hp < self.max_hp)
            return

        self.hp_bg.enabled = (dist <= 32.0 or self.hp < self.max_hp)
        if dist <= 45.0:
            self.anim_phase += dt * (8.5 if self.is_moving else 2.6)
            if self.float_emblem is not None:
                self.float_emblem.rotation_y += 110 * dt
            swing = math.sin(self.anim_phase) * (24 if self.is_moving else 4)
            if self.leg_l is not None and self.leg_r is not None:
                self.leg_l.rotation_x = swing
                self.leg_r.rotation_x = -swing
            if self.arm_l is not None and not self.has_riot_shield:
                self.arm_l.rotation_x = -swing * 0.8
            if self.arm_r is not None:
                self.arm_r.rotation_x = swing * 0.85

        dir_norm = to_pf.normalized() if dist > 0.05 else Vec3(0, 0, 1)
        self.rotation_y = math.degrees(math.atan2(dir_norm.x, dir_norm.z))

        self.los_timer -= dt
        if self.los_timer <= 0:
            self.los_timer = random.uniform(0.32, 0.50)
            if dist <= 42.0:
                ef, et = self.position + Vec3(0, 1.7, 0), player.position + Vec3(0, 1.4, 0)
                self.has_los = (check_projectile_segment_world(ef, et) is None)
                if self.has_los:
                    self.aggro = True
            else:
                self.has_los = False

        if not self.aggro or (not state.is_boss_floor and not self.has_los and any(not d.is_open and distance(self.position, d.position) < 8.0 for d in state.doors)):
            self.is_moving = False
            return

        if self.kind == 'healer':
            self.heal_cd -= dt
            if self.heal_cd <= 0:
                self.heal_cd = max(2.0, 3.6 * self.cd_mult)
                healed_any = False
                for ally in state.enemies:
                    if ally.alive and ally is not self and ally.kind != 'megaboss' and ally.hp < ally.max_hp and distance(self.position, ally.position) <= 15.0:
                        ally.hp = min(ally.max_hp, ally.hp + max(18, int(ally.max_hp * 0.22)))
                        ally.refresh_hp_bar()
                        spawn_sparks(ally.position + Vec3(0, 1.5, 0), color.lime, 3)
                        healed_any = True
                if healed_any:
                    spawn_sparks(self.position + Vec3(0, 2.2, 0), color.lime, 4)

        move_vec = Vec3(0, 0, 0)
        if self.kind in ('skeleton', 'riot_shield', 'armored'):
            if dist > 1.9:
                move_vec = dir_norm
        elif self.kind in ('mage', 'blind_mage', 'healer'):
            if self.has_los:
                if dist < 9.0:
                    move_vec = -dir_norm
                elif dist > 20.0:
                    move_vec = dir_norm
                else:
                    move_vec = Vec3(-dir_norm.z, 0, dir_norm.x) * (1 if int(time.time()) % 4 < 2 else -1) * 0.65
            else:
                move_vec = dir_norm
        elif dist > 2.4:
            move_vec = dir_norm

        self.is_moving = move_vec.length() > 0.01
        if self.is_moving:
            move_enemy_smart(self, move_vec, self.speed * move_vec.length(), dt)

        if self.attack_cd <= 0 and self.has_los:
            if self.kind in ('skeleton', 'riot_shield', 'armored') and dist <= 2.6:
                player.take_damage(self.damage)
                self.attack_cd = 0.95 * self.cd_mult
            elif self.kind == 'mage' and dist <= 38.0:
                aim = (player.position + Vec3(0, 1.1, 0)) - (self.position + Vec3(0, 1.5, 0))
                if aim.length() > 0.05:
                    Projectile(self.position + Vec3(0, 1.5, 0), aim, self.damage, speed=17.5 + self.proj_speed_bonus, col=color.red, is_enemy=True)
                self.attack_cd = 1.45 * self.cd_mult
            elif self.kind == 'blind_mage' and dist <= 38.0:
                aim = (player.position + Vec3(0, 1.1, 0)) - (self.position + Vec3(0, 1.6, 0))
                if aim.length() > 0.05:
                    Projectile(self.position + Vec3(0, 1.6, 0), aim, self.damage, speed=18.5 + self.proj_speed_bonus, col=color.white, is_enemy=True, scale_val=0.38, is_blind=True)
                self.attack_cd = 1.95 * self.cd_mult
            elif self.kind == 'healer' and dist <= 34.0:
                aim = (player.position + Vec3(0, 1.1, 0)) - (self.position + Vec3(0, 1.7, 0))
                if aim.length() > 0.05:
                    Projectile(self.position + Vec3(0, 1.7, 0), aim, self.damage, speed=16.5 + self.proj_speed_bonus, col=color.lime, is_enemy=True, scale_val=0.32)
                self.attack_cd = 2.0 * self.cd_mult
            elif self.kind == 'warden':
                if dist <= 2.9:
                    player.take_damage(self.damage)
                    self.attack_cd = 0.95 * self.cd_mult
                elif dist <= 40.0:
                    ba = (player.position + Vec3(0, 1.1, 0)) - (self.position + Vec3(0, 1.8, 0))
                    base_ang = math.atan2(ba.z, ba.x)
                    for off in (-0.22, 0, 0.22):
                        ang = base_ang + off
                        Projectile(self.position + Vec3(0, 1.8, 0), Vec3(math.cos(ang), -0.04, math.sin(ang)), max(10, self.damage - 4), speed=18.0 + self.proj_speed_bonus, col=color.orange, is_enemy=True)
                    self.attack_cd = 1.65 * self.cd_mult


# 3 个完全独立技能组的 BOSS 定义
BOSS_SKILL_SETS = {
    'seraph': ('homing', 'dive_bomb', 'feather_fan'),
    'dreadlord': ('leap_slam', 'shockwave', 'lava_eruption', 'tyrant_legion'),
    'void_weaver': ('snare_barrage', 'orbital', 'void_blink_cross', 'void_singularity'),
}

WEAKNESS_COLOR_KEYS = ('red', 'yellow', 'cyan', 'lime')
WEAKNESS_COLOR_MAP = {
    'red': color.red,
    'yellow': color.yellow,
    'cyan': color.cyan,
    'lime': color.lime,
}
WEAKNESS_COLOR_NAMES = {
    'red': '红色',
    'yellow': '黄色',
    'cyan': '青色',
    'lime': '绿色',
}


class SeraphIdol(Entity):
    def __init__(self, pos):
        gy = get_ground_y(pos.x, pos.z)
        super().__init__(position=Vec3(pos.x, gy, pos.z))
        self.alive = True
        self.max_hp = 45
        self.hp = self.max_hp
        self.hit_pos = Vec3(pos.x, gy + 3.0, pos.z)
        self.hit_radius = 1.45
        self.pulse_phase = random.uniform(0.0, math.pi * 2)
        self.heal_glow_timer = 0.0

        self.pedestal = Entity(parent=self, model=build_voxel_mesh([
            (0, 0.45, 0, 1.85, 0.90, 1.85, color.rgb32(68, 72, 92)),
            (0, 1.65, 0, 1.15, 1.55, 1.15, color.rgb32(96, 102, 128)),
            (0, 2.52, 0, 1.55, 0.25, 1.55, color.gold),
            (-0.68, 2.95, 0, 0.22, 0.90, 0.22, color.gold),
            (0.68, 2.95, 0, 0.22, 0.90, 0.22, color.gold),
        ]))
        self.lamp = Entity(parent=self, model='cube', color=color.cyan, scale=(1.05, 1.05, 1.05), position=(0, 3.35, 0), rotation=(35, 45, 0))
        self.label = Text(parent=self, text='回血神灯 [枪击引爆]', y=4.65, scale=6.2, origin=(0, 0), color=color.cyan, billboard=True)
        state.seraph_idols.append(self)

    def step(self, dt):
        if not self.alive:
            return False
        self.pulse_phase += dt * 3.0
        self.lamp.rotation_y += 65 * dt
        self.lamp.y = 3.35 + math.sin(self.pulse_phase) * 0.14
        if self.heal_glow_timer > 0:
            self.heal_glow_timer -= dt
            self.lamp.color = color.lime
        else:
            self.lamp.color = color.cyan
        return True

    def take_damage(self, amount):
        if not self.alive:
            return
        if state.is_boss_floor and not state.boss_activated:
            show_banner('请先进入战场触发 BOSS 战后再击碎神灯！', color.yellow, 1.2)
            return
        self.hp -= max(1, amount)
        self.lamp.color = color.white
        if self.hp <= 0:
            self.shatter()

    def shatter(self):
        if not self.alive:
            return
        self.alive = False
        if self in state.seraph_idols:
            state.seraph_idols.remove(self)
        spawn_sparks(self.hit_pos, color.gold, 10)
        if state.boss and state.boss.alive and state.boss.variant == 'seraph':
            dmg = max(1, int(round(state.boss.max_hp * 0.05)))
            state.boss.take_damage(dmg)
            rem = len(state.seraph_idols)
            show_banner(f'神灯被击碎！对 {state.boss.title} 造成 5% 最大生命伤害 (-{dmg})！剩余神像: {rem}', color.gold, 2.4)
        kill_entity_safe(self)


class BossWeaknessLamp(Entity):
    def __init__(self, pos):
        super().__init__(position=pos)
        self.alive = True
        self.hit_radius = 1.95
        self.color_idx = 0
        self.color_key = WEAKNESS_COLOR_KEYS[0]
        self.cycle_interval = 2.4
        self.cycle_timer = self.cycle_interval
        self.cooldown = 0.0

        self.frame = Entity(parent=self, model='cube', color=color.rgb32(42, 46, 58), scale=(3.4, 3.4, 0.35), position=(0, 0, 0.15))
        self.bulb = Entity(parent=self, model='cube', color=WEAKNESS_COLOR_MAP[self.color_key], scale=(2.55, 2.55, 0.45), position=(0, 0, -0.05))
        self.label = Text(parent=self, text='弱点共鸣灯: 红色 [对齐BOSS胸口颜色射击]', y=2.35, scale=8.5, origin=(0, 0), color=color.yellow, billboard=True)
        state.weakness_lamp = self

    def current_color(self):
        return color.dark_gray if self.cooldown > 0 else WEAKNESS_COLOR_MAP[self.color_key]

    def step(self, dt):
        if not self.alive:
            return False
        if self.cooldown > 0:
            self.cooldown = max(0.0, self.cooldown - dt)
            self.bulb.color = color.dark_gray
            self.label.text = f'弱点共鸣灯冷却中 ({self.cooldown:.1f}秒)'
            self.label.color = color.light_gray
            return True
        self.cycle_timer -= dt
        if self.cycle_timer <= 0:
            self.cycle_timer = self.cycle_interval
            self.color_idx = (self.color_idx + 1) % len(WEAKNESS_COLOR_KEYS)
            self.color_key = WEAKNESS_COLOR_KEYS[self.color_idx]
        c = WEAKNESS_COLOR_MAP[self.color_key]
        self.bulb.color = c
        self.label.text = f'弱点共鸣灯: {WEAKNESS_COLOR_NAMES[self.color_key]} [对齐BOSS胸口射击]'
        self.label.color = c
        return True

    def on_shot(self):
        if not self.alive:
            return
        if not state.boss or not state.boss.alive or state.boss.variant != 'dreadlord':
            return
        if not state.boss_activated:
            show_banner('请先踏入战场触发 BOSS 战！', color.yellow, 1.2)
            return
        if self.cooldown > 0:
            show_banner(f'弱点共鸣灯冷却中（剩余 {self.cooldown:.1f} 秒）！', color.light_gray, 1.2)
            return
        boss = state.boss
        if boss.ai_state == 'weakened':
            show_banner('BOSS 已经处于虚弱状态，请全力输出！', color.gold, 1.1)
            return
        if boss.skill_color_key is None or boss.ai_state == 'chase':
            show_banner('BOSS 尚未释放技能，请在 BOSS 胸口亮起技能颜色时匹配射击！', color.yellow, 1.5)
            return
        if self.color_key == boss.skill_color_key:
            self.cooldown = 15.0
            self.bulb.color = color.dark_gray
            boss.enter_weakened(5.0)
            show_banner(f'弱点共鸣命中（{WEAKNESS_COLOR_NAMES[self.color_key]}）！BOSS 陷入 5 秒虚弱瘫痪！（CD 15秒）', color.gold, 3.2)
        else:
            lamp_cn = WEAKNESS_COLOR_NAMES[self.color_key]
            boss_cn = WEAKNESS_COLOR_NAMES.get(boss.skill_color_key, '未知')
            show_banner(f'颜色未对齐！共鸣灯[{lamp_cn}] ≠ BOSS胸口[{boss_cn}]', color.orange, 1.4)


class MegaBoss(Entity):
    def __init__(self, pos, variant='seraph', room_id=1):
        super().__init__(position=pos)
        self.kind = 'megaboss'
        self.variant = variant
        self.room_id = room_id
        self.alive = True
        self.flash_timer = 0.0
        self.enraged = False
        self.move_radius = 1.6
        self.steer_sign = 1
        self.steer_lock_timer = 0.0
        self.orbit_ring = None
        self.wing_l = self.wing_r = self.halo_ring = self.weapon_arm = self.off_arm = None
        self.idol_heal_timer = 0.0
        self.skill_color_key = None
        self.weakened_timer = 0.0
        self.weakened_phase = 0.0

        self.tier = tier = max(1, state.floor // 3)
        if tier == 1:
            self.max_hp = 7200
            self.damage = 24
            self.tier_cd_mult = 1.12
        else:
            self.max_hp = int(round(6800 * (1.0 + 0.42 * (tier - 1) + 0.12 * ((tier - 1) ** 2))))
            self.damage = int(round(22 + (tier - 1) * 5 + ((tier - 1) ** 2) * 1.5))
            self.tier_cd_mult = max(0.82, 1.04 - (tier - 1) * 0.06)
        if variant == 'dreadlord':
            self.max_hp = int(round(self.max_hp * 0.85))
            self.damage = max(18, int(round(self.damage * 0.82)))
            self.tier_cd_mult = max(self.tier_cd_mult, 1.08)
        self.hp = self.max_hp

        if variant == 'seraph':
            self.title, self.speed, self.y = '天空炽天使（飞行）', 6.8 if tier == 1 else (7.4 + (tier - 1) * 0.35), 5.0 if tier == 1 else 5.5
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 2.2, 2.0, 3.8, 0.90
            self.base_color = color.rgb32(62, 96, 198)
            self.body = Entity(parent=self, model='cube', color=self.base_color, scale=(2.35, 2.10, 1.45), position=(0, 1.85, 0))
            Entity(parent=self, model=build_voxel_mesh([
                (0, 0.35, 0, 1.55, 1.45, 0.95, color.rgb32(225, 232, 250)),
                (0, 2.55, 0, 2.75, 0.42, 1.58, color.gold),
                (-1.55, 2.55, 0, 0.95, 0.72, 1.02, color.gold, 0, 0, 18),
                (1.55, 2.55, 0, 0.95, 0.72, 1.02, color.gold, 0, 0, -18),
                (0, 3.72, 0, 1.08, 1.08, 1.08, color.gold, 0, 45, 0),
                (0, 3.78, 0.54, 0.82, 0.22, 0.22, color.cyan),
            ]))
            halo_parts = []
            for ang in range(0, 360, 45):
                r = math.radians(ang)
                halo_parts.append((math.cos(r) * 1.15, 0, math.sin(r) * 1.15, 0.24, 0.24, 0.24, color.gold))
            self.halo_ring = Entity(parent=self, model=build_voxel_mesh(halo_parts), position=(0, 4.65, -0.15))
            self.wing_l = Entity(parent=self, model=build_voxel_mesh([
                (-1.3, 0.2, 0, 2.8, 0.42, 0.20, color.cyan, 0, 0, 16),
                (-2.2, -0.35, 0, 2.5, 0.42, 0.20, color.white, 0, 0, 6),
                (-1.6, -0.95, 0, 2.0, 0.42, 0.20, color.cyan, 0, 0, -4),
            ]), position=(-1.1, 2.45, -0.55))
            self.wing_r = Entity(parent=self, model=build_voxel_mesh([
                (1.3, 0.2, 0, 2.8, 0.42, 0.20, color.cyan, 0, 0, -16),
                (2.2, -0.35, 0, 2.5, 0.42, 0.20, color.white, 0, 0, -6),
                (1.6, -0.95, 0, 2.0, 0.42, 0.20, color.cyan, 0, 0, 4),
            ]), position=(1.1, 2.45, -0.55))
            self.weapon_arm = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.35, 1.3, 0.22, 0.22, 4.4, color.gold),
                (0, -0.35, 3.45, 0.48, 0.48, 1.15, color.cyan),
            ]), position=(1.65, 2.25, 0.25))
            self.core_orb = Entity(parent=self, model='cube', color=color.yellow, scale=0.95, position=(0, 2.0, 0.88), rotation=(35, 45, 0))
        elif variant == 'dreadlord':
            self.title, self.speed, self.y = '深渊暴君领主', 4.6 + (tier - 1) * 0.20, get_ground_y(pos.x, pos.z)
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 2.3, 2.1, 4.7, 0.95
            self.base_color = color.rgb32(142, 22, 42)
            iron = color.rgb32(34, 30, 42)
            self.body = Entity(parent=self, model='cube', color=self.base_color, scale=(2.75, 2.45, 1.95), position=(0, 2.55, 0))
            Entity(parent=self, model=build_voxel_mesh([
                (-0.78, 0.78, 0, 0.76, 1.55, 0.84, iron),
                (0.78, 0.78, 0, 0.76, 1.55, 0.84, iron),
                (0, 3.65, 0, 4.35, 0.95, 1.80, iron),
                (-1.85, 3.95, 0, 1.25, 1.05, 1.35, color.gold, 0, 0, 18),
                (1.85, 3.95, 0, 1.25, 1.05, 1.35, color.gold, 0, 0, -18),
                (0, 4.72, 0, 1.26, 1.25, 1.26, iron),
                (0, 4.78, 0.62, 0.95, 0.24, 0.25, color.red),
                (-0.75, 5.55, 0, 0.30, 1.45, 0.30, color.orange, 0, 0, 22),
                (0.75, 5.55, 0, 0.30, 1.45, 0.30, color.orange, 0, 0, -22),
            ]))
            self.off_arm = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.75, 0.2, 0.65, 1.65, 0.72, iron),
                (-0.2, -0.85, 0.75, 1.35, 2.45, 0.28, color.rgb32(190, 45, 45)),
            ]), position=(-1.95, 3.25, 0.2))
            self.weapon_arm = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.75, 0.2, 0.65, 1.65, 0.72, iron),
                (0, -1.35, 0.65, 0.95, 0.22, 0.36, color.gold),
                (0, -1.35, 2.55, 0.34, 0.16, 4.2, color.rgb32(255, 70, 50)),
            ]), position=(1.95, 3.25, 0.2))
            self.core_orb = Entity(parent=self, model='cube', color=color.cyan, scale=1.0, position=(0, 2.75, 1.05), rotation=(35, 45, 0))
        else:
            self.title, self.speed, self.y = '虚空编织者·卡奥斯', 6.4 + (tier - 1) * 0.30, get_ground_y(pos.x, pos.z) + 1.4
            self.hit_radius, self.hit_height, self.head_height, self.head_radius = 2.1, 2.1, 4.2, 0.90
            self.base_color = color.rgb32(82, 26, 138)
            self.body = Entity(parent=self, model='cube', color=self.base_color, scale=(2.05, 2.25, 2.05), position=(0, 2.45, 0), rotation_y=45)
            Entity(parent=self, model=build_voxel_mesh([
                (0, 0.95, 0, 2.45, 1.65, 2.45, color.rgb32(42, 14, 76), 0, 45, 0),
                (0, 3.52, 0, 2.95, 0.68, 2.95, color.rgb32(28, 16, 44)),
                (-1.55, 3.62, 0, 1.15, 0.55, 1.15, color.gold, 0, 0, 22),
                (1.55, 3.62, 0, 1.15, 0.55, 1.15, color.gold, 0, 0, -22),
                (0, 4.25, 0, 1.08, 1.18, 1.08, color.magenta, 0, 45, 0),
                (0, 4.65, -0.08, 1.32, 0.72, 1.32, color.rgb32(22, 10, 36), -14, 0, 0),
            ]))
            halo_parts = []
            for ang in range(0, 360, 45):
                r = math.radians(ang)
                halo_parts.append((math.cos(r) * 1.45, 0, math.sin(r) * 1.45, 0.24, 0.44, 0.24, color.gold))
            self.halo_ring = Entity(parent=self, model=build_voxel_mesh(halo_parts), position=(0, 4.55, -0.35), rotation_x=65)
            self.weapon_arm = Entity(parent=self, model=build_voxel_mesh([
                (0, -0.35, 0.55, 0.20, 4.5, 0.20, color.gold),
                (0, 2.05, 0.55, 0.62, 0.62, 0.62, color.magenta, 30, 45, 0),
            ]), position=(1.65, 2.85, 0.45))
            self.core_orb = Entity(parent=self, model='cube', color=color.gold, scale=0.98, position=(0, 2.35, 1.28), rotation=(35, 45, 0))
            orbit_parts = []
            for ang in (0, 90, 180, 270):
                rad = math.radians(ang)
                orbit_parts.append((math.cos(rad) * 2.55, 0, math.sin(rad) * 2.55, 0.45, 2.1, 0.45, color.rgb32(150, 70, 230)))
            self.orbit_ring = Entity(parent=self, model=build_voxel_mesh(orbit_parts), position=(0, 2.2, 0))

        self.ai_state = 'chase'
        self.skill_cd = 1.6 * self.tier_cd_mult
        self.melee_cd = 0.0
        self.telegraph_timer = 0.0
        self.exec_timer = 0.0
        self.exec_duration = 0.75
        self.current_skill = None
        self.leap_start = Vec3(pos)
        self.leap_target = Vec3(pos)
        self.dive_start = Vec3(pos)
        self.dive_target = Vec3(pos)
        self.barrage_wave_timer = 0.0
        self.nova_wave_timer = 0.0
        self.nova_spin = 0.0
        self.feather_wave_timer = 0.0
        self.cross_wave_timer = 0.0
        self.cross_phase = 0
        self.second_wave_pending = False

        state.enemies.append(self)
        state.boss = self
        boss_ui_group.enabled = (not state.is_boss_floor) or state.boss_activated
        if boss_ui_group.enabled:
            update_boss_bar()

    def take_damage(self, amount, knockback_dir=None):
        if not self.alive:
            return
        if state.is_boss_floor and not state.boss_activated:
            show_banner('请先进入战斗房间深处触发 BOSS 战！', color.yellow, 1.1)
            return
        eff_amt = amount
        if self.enraged and self.tier >= 2 and self.variant != 'dreadlord':
            eff_amt = max(1, int(round(eff_amt * 0.80)))
        self.hp = max(0, self.hp - eff_amt)
        self.body.color = color.white
        self.flash_timer = 0.06
        enrage_ratio = 0.65 if self.tier >= 2 else 0.52
        if not self.enraged and self.hp <= self.max_hp * enrage_ratio:
            self.enraged = True
            self.base_color = color.rgb32(205, 25, 25) if self.variant != 'void_weaver' else color.rgb32(155, 20, 195)
            self.speed *= 1.18 if self.variant == 'dreadlord' else (1.38 if self.tier == 1 else 1.42)
            self.skill_cd = min(self.skill_cd, 0.55)
            if self.tier >= 2 and self.variant != 'dreadlord':
                self._spawn_minions(['warden', 'healer', 'armored'], min(3, self.tier))
                show_banner('高阶 BOSS 狂暴二阶段！深渊护甲（减伤20%）+ 精锐护卫增援！', color.red, 3.4)
            else:
                show_banner('BOSS 狂暴二阶段！弹幕与攻势全面强化！', color.red, 3.2)
            spawn_sparks(self.position + Vec3(0, 2.5, 0), color.red, 10)
        update_boss_bar()
        if self.hp <= 0:
            self.die()

    def enter_weakened(self, duration=5.0):
        if not self.alive:
            return
        self.ai_state = 'weakened'
        self.weakened_timer = duration
        self.weakened_phase = 0.0
        self.second_wave_pending = False
        self.skill_color_key = None
        self.core_orb.color = color.dark_gray
        self.core_orb.scale = 1.0
        spawn_sparks(self.position + Vec3(0, 2.5, 0), color.gold, 12)
        boss_warn_text.text = f'★ BOSS 虚弱瘫痪中！全力输出！（{duration:.1f}秒）'
        boss_warn_text.color = color.gold

    def die(self):
        if not self.alive:
            return
        self.alive = False
        if self in state.enemies:
            state.enemies.remove(self)
        state.boss = None
        state.bosses_killed += 1
        boss_ui_group.enabled = False
        boss_warn_text.text = ''
        if state.boss_gate_door is not None:
            state.boss_gate_door.locked = False
            state.boss_gate_door.status_bar.color = color.orange
        spawn_sparks(self.position + Vec3(0, 2.5, 0), color.gold, 12)
        for _ in range(24):
            GoldCoin(self.position + Vec3(random.uniform(-3.0, 3.0), 0.7, random.uniform(-3.0, 3.0)), value=random.randint(14, 22))
        r_id = self.room_id
        kill_entity_safe(self)
        check_room_clear(r_id)
        check_portal_unlock()
        show_banner('击败 BOSS！商店大门已解锁，后续楼层怪物将持续进化！', color.gold, 3.5)
        update_hud()

    def _spawn_minions(self, choices, target_count):
        ax0, ax1, az0, az1, acx, acz = state.arena_bounds
        spawned = 0
        for ang_deg in (0, 90, 180, 270, 45, 135, 225, 315):
            if spawned >= target_count:
                break
            rad = math.radians(ang_deg)
            sx, sz = find_nearest_free_pos(clamp(self.x + math.cos(rad) * 6.5, ax0 + 1.0, ax1 - 1.0), clamp(self.z + math.sin(rad) * 6.5, az0 + 1.0, az1 - 1.0), 0.95, max_search=6.0)
            gy = get_ground_y(sx, sz)
            if not is_blocked_for_enemy(sx, sz, 0.95, gy):
                Enemy(Vec3(sx, gy, sz), kind=random.choice(choices), room_id=self.room_id)
                spawned += 1
        while spawned < target_count:
            fx, fz = find_nearest_free_pos(acx + random.uniform(-4, 4), acz + random.uniform(-4, 4), 0.95)
            Enemy(Vec3(fx, get_ground_y(fx, fz), fz), kind=random.choice(choices), room_id=self.room_id)
            spawned += 1

    def start_skill(self):
        alive_minions = sum(1 for e in state.enemies if e.alive and e.kind != 'megaboss')
        max_minions = (5 if self.enraged else 3) if self.tier == 1 else (8 if self.enraged else 4)

        if self.variant == 'seraph':
            skills = ['homing', 'dive_bomb', 'feather_fan']
        elif self.variant == 'dreadlord':
            skills = ['leap_slam', 'leap_slam', 'lava_eruption'] if player.y > 1.0 else ['leap_slam', 'shockwave', 'lava_eruption']
            if alive_minions < (4 if self.enraged else 2):
                skills.append('tyrant_legion')
        else:
            skills = ['snare_barrage', 'orbital', 'void_blink_cross', 'void_singularity']

        self.current_skill = random.choice(skills)
        self.ai_state = 'telegraph'
        self.skill_color_key = None
        t_mult = (0.72 if self.enraged else 1.0) * max(0.78, self.tier_cd_mult)

        if self.current_skill == 'homing':
            self.telegraph_timer, self.core_orb.color = 0.95 * t_mult, color.magenta
            boss_warn_text.text, boss_warn_text.color = '[警告] 天空炽天使发射追踪光羽导弹！举盾或绕柱躲避！', color.magenta
        elif self.current_skill == 'dive_bomb':
            self.telegraph_timer, self.core_orb.color = 1.05 * t_mult, color.red
            boss_warn_text.text, boss_warn_text.color = '[警告] 高空炽天俯冲轰炸！快冲刺躲开！', color.red
        elif self.current_skill == 'feather_fan':
            self.telegraph_timer, self.core_orb.color = 0.90 * t_mult, color.cyan
            boss_warn_text.text, boss_warn_text.color = '[警告] 圣光羽翼密集扫射！快找掩体或举盾！', color.cyan
        elif self.current_skill == 'leap_slam':
            self.skill_color_key = 'red'
            self.telegraph_timer, self.core_orb.color = 1.15 * t_mult, color.red
            boss_warn_text.text, boss_warn_text.color = '[警告] 暴君飞扑袭来 [胸口:红色]！可闪避或打对面红灯瘫痪！', color.red
        elif self.current_skill == 'shockwave':
            self.skill_color_key = 'cyan'
            self.telegraph_timer, self.core_orb.color = 1.25 * t_mult, color.cyan
            boss_warn_text.text = '[警告] 双重震地波 [胸口:青色]！跳起或打对面青灯瘫痪！' if self.enraged else '[警告] 震地冲击波 [胸口:青色]！跳起或打对面青灯瘫痪！'
            boss_warn_text.color = color.cyan
        elif self.current_skill == 'lava_eruption':
            self.skill_color_key = 'yellow'
            self.telegraph_timer, self.core_orb.color = 1.15 * t_mult, color.yellow
            boss_warn_text.text, boss_warn_text.color = '[警告] 暴君引爆地脉熔岩 [胸口:黄色]！移动或打对面黄灯瘫痪！', color.yellow
        elif self.current_skill == 'tyrant_legion':
            self.skill_color_key = 'lime'
            self.telegraph_timer, self.core_orb.color = 1.15 * t_mult, color.lime
            boss_warn_text.text, boss_warn_text.color = '[警告] 暴君军团集结 [胸口:绿色]！可打对面绿灯中断！', color.lime
        elif self.current_skill == 'snare_barrage':
            self.telegraph_timer, self.core_orb.color = 0.95 * t_mult, color.cyan
            boss_warn_text.text, boss_warn_text.color = '[警告] 秘法禁锢 + 虚空高密齐射！举盾防御！', color.cyan
        elif self.current_skill == 'orbital':
            self.telegraph_timer, self.core_orb.color = 1.0 * t_mult, color.yellow
            boss_warn_text.text, boss_warn_text.color = '[警告] 虚空轨道火柱轰炸！保持高速移动！', color.yellow
        elif self.current_skill == 'void_blink_cross':
            self.telegraph_timer, self.core_orb.color = 0.90 * t_mult, color.rgb32(210, 90, 255)
            boss_warn_text.text, boss_warn_text.color = '[警告] 虚空空间折跃！闪现后将倾泻十字星雨！', color.rgb32(210, 120, 255)
        elif self.current_skill == 'void_singularity':
            self.telegraph_timer, self.core_orb.color = 0.95 * t_mult, color.magenta
            boss_warn_text.text, boss_warn_text.color = '[警告] 虚空塌缩降临！虚空雷柱与秘法追兵正在涌现！', color.magenta

    def step(self, dt):
        if not self.alive:
            return
        if self.orbit_ring is not None:
            self.orbit_ring.rotation_y += (150 if self.enraged else 75) * dt
        if self.halo_ring is not None:
            self.halo_ring.rotation_y += (135 if self.enraged else 60) * dt
        if self.wing_l is not None and self.wing_r is not None:
            flap = math.sin(time.time() * (8.5 if self.enraged else 4.8)) * 18.0
            self.wing_l.rotation_y = flap
            self.wing_r.rotation_y = -flap
        if state.is_boss_floor and not state.boss_activated:
            return
        if self.flash_timer > 0:
            self.flash_timer -= dt
            if self.flash_timer <= 0:
                self.body.color = self.base_color

        if self.ai_state == 'weakened':
            self.weakened_timer -= dt
            self.weakened_phase += dt * 7.5
            self.y = lerp(self.y, get_ground_y(self.x, self.z) - 0.85, min(1.0, dt * 10))
            self.rotation_x = lerp(self.rotation_x, 26.0, min(1.0, dt * 10))
            self.rotation_z = math.sin(self.weakened_phase) * 14.0
            self.rotation_y += math.sin(self.weakened_phase * 1.4) * 35.0 * dt
            self.core_orb.color = color.dark_gray
            self.core_orb.scale = 0.95
            if self.weapon_arm is not None:
                self.weapon_arm.rotation_x = lerp(self.weapon_arm.rotation_x, 38.0, min(1.0, dt * 8))
            if self.off_arm is not None:
                self.off_arm.rotation_x = lerp(self.off_arm.rotation_x, 28.0, min(1.0, dt * 8))
            boss_warn_text.text = f'★ BOSS 虚弱瘫痪中！全力输出！（{max(0.0, self.weakened_timer):.1f}秒）'
            boss_warn_text.color = color.gold
            if self.weakened_timer <= 0:
                self.ai_state = 'chase'
                self.rotation_x = 0.0
                self.rotation_z = 0.0
                self.y = get_ground_y(self.x, self.z)
                self.skill_cd = 1.4 * self.tier_cd_mult
                boss_warn_text.text = ''
            return

        self.rotation_x = lerp(self.rotation_x, 0.0, min(1.0, dt * 12))
        self.rotation_z = lerp(self.rotation_z, 0.0, min(1.0, dt * 12))
        self.melee_cd = max(0.0, self.melee_cd - dt)
        ax0, ax1, az0, az1, acx, acz = state.arena_bounds

        if self.weapon_arm is not None:
            self.weapon_arm.rotation_x = math.sin(time.time() * 4.2) * (22 if self.ai_state == 'executing' else 10)
        if self.off_arm is not None:
            self.off_arm.rotation_x = -math.sin(time.time() * 4.2) * 8

        if self.variant == 'dreadlord' and not (self.ai_state == 'executing' and self.current_skill == 'leap_slam'):
            self.y = lerp(self.y, get_ground_y(self.x, self.z), min(1.0, dt * 14))
        elif self.variant == 'void_weaver':
            target_vy = get_ground_y(self.x, self.z) + 1.35 + math.sin(time.time() * 2.6) * 0.35
            self.y = lerp(self.y, target_vy, min(1.0, dt * 10))

        # 会飞 BOSS（天空炽天使）靠近场上存活神像时缓慢回血
        if self.variant == 'seraph' and state.seraph_idols:
            self.idol_heal_timer = max(0.0, self.idol_heal_timer - dt)
            near_idol = None
            for idol in state.seraph_idols:
                if idol.alive and math.hypot(self.x - idol.x, self.z - idol.z) <= 15.0:
                    near_idol = idol
                    break
            if near_idol is not None and self.hp < self.max_hp:
                near_idol.heal_glow_timer = 0.25
                if self.idol_heal_timer <= 0:
                    self.idol_heal_timer = 0.50
                    heal_amt = max(1, int(round(self.max_hp * 0.008)))
                    self.hp = min(self.max_hp, self.hp + heal_amt)
                    update_boss_bar()
                    spawn_sparks(self.position + Vec3(0, 2.2, 0), color.lime, 4)

        to_p = player.position - self.position
        to_pf = Vec3(to_p.x, 0, to_p.z)
        dist_flat = to_pf.length()
        dir_norm = to_pf.normalized() if dist_flat > 0.05 else Vec3(0, 0, 1)

        if self.ai_state == 'chase':
            self.skill_color_key = None
            self.core_orb.color = color.red if self.enraged else (color.gold if self.variant == 'void_weaver' else color.cyan)
            self.rotation_y = math.degrees(math.atan2(dir_norm.x, dir_norm.z))
            if self.variant == 'seraph':
                desired_y = max(4.0, player.y + (3.3 if self.tier == 1 else 3.8) + math.sin(time.time() * 2.5) * 1.0)
                self.y = lerp(self.y, desired_y, dt * 5.0)
                strafe = Vec3(-dir_norm.z, 0, dir_norm.x)
                move_d = dir_norm * (1.0 if dist_flat > 13 else (-0.7 if dist_flat < 5.5 else 0.2)) + strafe * 0.90
                if self.hp < self.max_hp * 0.92 and state.seraph_idols:
                    nearest_idol = min(state.seraph_idols, key=lambda idl: math.hypot(self.x - idl.x, self.z - idl.z))
                    to_idol = Vec3(nearest_idol.x - self.x, 0, nearest_idol.z - self.z)
                    if to_idol.length() > 2.0:
                        move_d += to_idol.normalized() * 0.55
                if self.x < ax0 + 4 or self.x > ax1 - 4 or self.z < az0 + 4 or self.z > az1 - 4:
                    move_d += Vec3(acx - self.x, 0, acz - self.z).normalized() * 1.2
                if move_d.length() > 0.01:
                    move_d = move_d.normalized()
                    self.x = clamp(self.x + move_d.x * self.speed * dt, ax0 - 1.0, ax1 + 1.0)
                    self.z = clamp(self.z + move_d.z * self.speed * dt, az0 - 1.0, az1 + 1.0)
            elif self.variant == 'void_weaver':
                strafe = Vec3(-dir_norm.z, 0, dir_norm.x) * (1 if int(time.time() * 0.5) % 2 == 0 else -1)
                if dist_flat < 13.0:
                    move_d = -dir_norm * 0.85 + strafe * 0.65
                elif dist_flat > 26.0:
                    move_d = dir_norm * 0.90 + strafe * 0.45
                else:
                    move_d = strafe
                if move_d.length() > 0.01:
                    move_enemy_smart(self, move_d, self.speed, dt)
            else:
                if dist_flat > 1.8:
                    move_enemy_smart(self, dir_norm, self.speed, dt)
                if dist_flat <= 3.1 and self.melee_cd <= 0:
                    melee_dmg = int(self.damage * 1.25) if self.enraged else self.damage
                    player.take_damage(melee_dmg)
                    self.melee_cd = 0.88 if self.enraged else 1.20
            self.skill_cd -= dt
            if self.skill_cd <= 0:
                self.start_skill()

        elif self.ai_state == 'telegraph':
            self.rotation_y = math.degrees(math.atan2(dir_norm.x, dir_norm.z))
            self.core_orb.scale = (1.38 if self.variant == 'dreadlord' else 1.1) + 0.35 * abs(math.sin(time.time() * 16))
            self.telegraph_timer -= dt
            if self.telegraph_timer <= 0:
                self.core_orb.scale = 1.25 if self.variant == 'dreadlord' else 1.1
                boss_warn_text.text = ''
                self.ai_state = 'executing'

                if self.current_skill == 'homing':
                    origin = self.position + Vec3(0, self.hit_height, 0)
                    n_homing = (6 if self.enraged else 4) if self.tier == 1 else (10 if self.enraged else 6)
                    h_spd = (15.5 if self.enraged else 12.2) if self.tier == 1 else (17.5 if self.enraged else 13.8)
                    for _ in range(n_homing):
                        sv = Vec3(random.uniform(-0.45, 0.45), random.uniform(0.08, 0.50), random.uniform(-0.45, 0.45))
                        Projectile(origin, (player.position - origin).normalized() + sv, max(8, self.damage - 7), speed=h_spd, col=color.magenta, is_enemy=True, scale_val=0.46, is_homing=True, life=3.6 if self.tier == 1 else 4.0)
                    self.exec_timer = 0.55

                elif self.current_skill == 'dive_bomb':
                    tx, tz = clamp(player.x, ax0, ax1), clamp(player.z, az0, az1)
                    self.dive_start = Vec3(self.x, self.y, self.z)
                    self.dive_target = Vec3(tx, get_ground_y(tx, tz) + 1.2, tz)
                    self.exec_duration = self.exec_timer = 0.72 if self.tier == 1 else (0.68 if self.enraged else 0.75)

                elif self.current_skill == 'feather_fan':
                    self.exec_timer = 1.10 if self.tier == 1 else 1.15
                    self.feather_wave_timer = 0.01

                elif self.current_skill == 'leap_slam':
                    tx, tz = find_nearest_free_pos(clamp(player.x, ax0, ax1), clamp(player.z, az0, az1), self.move_radius + 0.5)
                    self.leap_start = Vec3(self.x, self.y, self.z)
                    self.leap_target = Vec3(tx, get_ground_y(tx, tz), tz)
                    self.exec_duration = self.exec_timer = 0.65 if self.enraged else 0.75

                elif self.current_skill == 'shockwave':
                    Shockwave(self.position, max_radius=50.0, speed=22.0 if self.enraged else 20.0, damage=self.damage)
                    player.add_shake(0.24, 0.07)
                    self.second_wave_pending = self.enraged
                    self.exec_timer = 0.60 if self.enraged else 0.4

                elif self.current_skill == 'nova_vortex':
                    self.exec_timer = 1.20
                    self.nova_wave_timer = 0.01
                    self.nova_spin = random.uniform(0.0, math.pi * 2)

                elif self.current_skill == 'lava_eruption':
                    px = clamp(player.x, ax0, ax1)
                    pz = clamp(player.z, az0, az1)
                    DynamicFloorZone(Vec3(px, 0, pz), size=5.8)
                    extra_lava = 3 if self.enraged else 2
                    for _ in range(extra_lava):
                        tx = clamp(px + random.uniform(-9.0, 9.0), ax0, ax1)
                        tz = clamp(pz + random.uniform(-9.0, 9.0), az0, az1)
                        DynamicFloorZone(Vec3(tx, 0, tz), size=5.6)
                    self.exec_timer = 0.55

                elif self.current_skill == 'tyrant_legion':
                    self._spawn_minions(['riot_shield', 'armored', 'warden'], 4 if self.enraged else 2)
                    self.exec_timer = 0.40

                elif self.current_skill == 'snare_barrage':
                    player.apply_snare(1.55)
                    self.exec_timer = 1.30 if self.enraged else 1.25
                    self.barrage_wave_timer = 0.20

                elif self.current_skill == 'orbital':
                    OrbitalStrike(player.position, damage=self.damage + 4)
                    for _ in range(6 if self.enraged else 3):
                        OrbitalStrike(player.position + Vec3(random.uniform(-8.5, 8.5), 0, random.uniform(-8.5, 8.5)), damage=self.damage + 4)
                    self.exec_timer = 0.55

                elif self.current_skill == 'void_blink_cross':
                    spawn_sparks(self.position + Vec3(0, 2.0, 0), color.magenta, 8)
                    opp_x = clamp(2.0 * acx - player.x + random.uniform(-10, 10), ax0 + 2.0, ax1 - 2.0)
                    opp_z = clamp(2.0 * acz - player.z + random.uniform(-10, 10), az0 + 2.0, az1 - 2.0)
                    fx, fz = find_nearest_free_pos(opp_x, opp_z, self.move_radius + 0.5)
                    self.x, self.z = fx, fz
                    self.y = get_ground_y(fx, fz) + 1.4
                    spawn_sparks(self.position + Vec3(0, 2.0, 0), color.gold, 8)
                    self.exec_timer = 0.90
                    self.cross_wave_timer = 0.01
                    self.cross_phase = 0

                elif self.current_skill == 'void_singularity':
                    ring_n = 6 if self.enraged else 4
                    base_a = random.uniform(0.0, math.pi * 2)
                    for i in range(ring_n):
                        ang = base_a + (2 * math.pi * i / ring_n)
                        dist_r = random.uniform(4.8, 8.2)
                        tx = clamp(player.x + math.cos(ang) * dist_r, ax0, ax1)
                        tz = clamp(player.z + math.sin(ang) * dist_r, az0, az1)
                        OrbitalStrike(Vec3(tx, 0, tz), damage=self.damage + 2, delay=1.15)
                    alive_minions = sum(1 for e in state.enemies if e.alive and e.kind != 'megaboss')
                    if alive_minions < (8 if self.enraged else 4):
                        self._spawn_minions(['blind_mage', 'healer', 'mage'], 4 if self.enraged else 2)
                    self.exec_timer = 0.50

        elif self.ai_state == 'executing':
            self.exec_timer -= dt

            if self.current_skill == 'feather_fan':
                self.feather_wave_timer -= dt
                if self.feather_wave_timer <= 0:
                    self.feather_wave_timer = (0.34 if self.enraged else 0.42) if self.tier == 1 else (0.28 if self.enraged else 0.36)
                    origin = self.position + Vec3(0, self.hit_height, 0)
                    aim = (player.position + Vec3(0, 1.1, 0)) - origin
                    ba = math.atan2(aim.z, aim.x)
                    base_dy = aim.normalized().y
                    n_fan = (14 if self.enraged else 10) if self.tier == 1 else (20 if self.enraged else 12)
                    arc_half = 0.62 if self.enraged else 0.50
                    fan_spd = (19.0 if self.enraged else 16.0) if self.tier == 1 else (22.0 if self.enraged else 18.5)
                    for i in range(n_fan):
                        frac = (i / max(1, n_fan - 1)) * 2.0 - 1.0
                        ang = ba + frac * arc_half + random.uniform(-0.03, 0.03)
                        dy_off = ((i % 3) - 1) * 0.09 + random.uniform(-0.04, 0.04)
                        Projectile(origin, Vec3(math.cos(ang), clamp(base_dy + dy_off, -0.45, 0.20), math.sin(ang)), max(8, self.damage - 8), speed=fan_spd * random.uniform(0.9, 1.12), col=color.yellow if i % 2 == 0 else color.cyan, is_enemy=True, scale_val=0.38, life=3.8)

            elif self.current_skill == 'snare_barrage':
                self.barrage_wave_timer -= dt
                if self.barrage_wave_timer <= 0:
                    self.barrage_wave_timer = 0.26 if self.enraged else 0.35
                    origin = self.position + Vec3(0, self.hit_height, 0)
                    aim = (player.position + Vec3(0, 1.1, 0)) - origin
                    ba = math.atan2(aim.z, aim.x)
                    base_dy = aim.normalized().y
                    n_barrage = 16 if self.enraged else 10
                    arc_half = 0.58 if self.enraged else 0.44
                    for i in range(n_barrage):
                        frac = (i / max(1, n_barrage - 1)) * 2.0 - 1.0
                        ang = ba + frac * arc_half
                        dy_alt = 0.07 if i % 2 == 0 else -0.05
                        Projectile(origin, Vec3(math.cos(ang), clamp(base_dy + dy_alt, -0.35, 0.25), math.sin(ang)), self.damage - 8, speed=21.5 if self.enraged else 19.0, col=color.cyan, is_enemy=True, scale_val=0.40, life=3.8)

            elif self.current_skill == 'nova_vortex':
                self.nova_wave_timer -= dt
                if self.nova_wave_timer <= 0:
                    self.nova_wave_timer = 0.42
                    origin_y = max(get_ground_y(self.x, self.z) + 1.8, self.y + 2.2)
                    origin = Vec3(self.x, origin_y, self.z)
                    n_shots = 42 if self.enraged else 24
                    base_dy = clamp(((player.y + 1.0) - origin.y) * 0.035, -0.16, 0.16)
                    base_spd = 19.5 if self.enraged else 16.0
                    for i in range(n_shots):
                        ang = self.nova_spin + (2 * math.pi * i / n_shots) + random.uniform(-0.22, 0.22)
                        tier_b = i % 4
                        if tier_b == 0:
                            dy = base_dy + random.uniform(-0.18, -0.04)
                            col = color.rgb32(255, 85, 165)
                        elif tier_b == 1:
                            dy = base_dy + random.uniform(-0.03, 0.09)
                            col = color.rgb32(255, 120, 210)
                        elif tier_b == 2:
                            dy = base_dy + random.uniform(0.10, 0.24)
                            col = color.rgb32(215, 75, 255)
                        else:
                            dy = base_dy + random.uniform(-0.22, 0.32)
                            col = color.orange
                        dy = clamp(dy, -0.26, 0.34)
                        spd = base_spd * random.uniform(0.75, 1.32)
                        Projectile(origin, Vec3(math.cos(ang), dy, math.sin(ang)), self.damage - 6, speed=spd, col=col, is_enemy=True, scale_val=0.38, life=3.8)
                    self.nova_spin += random.uniform(0.28, 0.65)

            elif self.current_skill == 'void_blink_cross':
                self.cross_wave_timer -= dt
                if self.cross_wave_timer <= 0:
                    self.cross_wave_timer = 0.42
                    origin = Vec3(self.x, max(get_ground_y(self.x, self.z) + 1.8, self.y + 1.8), self.z)
                    n_cross = 36 if self.enraged else 20
                    base_dy = clamp(((player.y + 1.0) - origin.y) * 0.03, -0.18, 0.15)
                    rot_offset = self.cross_phase * (math.pi / 8.0)
                    for i in range(n_cross):
                        beam = i % 8
                        ang = rot_offset + beam * (math.pi / 4.0) + random.uniform(-0.14, 0.14)
                        layer = (i // 8) % 3
                        dy = clamp(base_dy + (layer - 1) * 0.13 + random.uniform(-0.05, 0.05), -0.24, 0.28)
                        spd = (21.0 if self.enraged else 17.5) * (0.85 + 0.14 * layer)
                        Projectile(origin, Vec3(math.cos(ang), dy, math.sin(ang)), self.damage - 6, speed=spd, col=color.rgb32(195, 85, 255) if layer != 1 else color.gold, is_enemy=True, scale_val=0.38, life=3.8)
                    self.cross_phase += 1

            elif self.current_skill == 'dive_bomb':
                t = clamp(1.0 - self.exec_timer / max(0.01, self.exec_duration), 0.0, 1.0)
                self.position = lerp(self.dive_start, self.dive_target, t)
                if self.exec_timer <= 0:
                    self.y = max(self.y, 3.2)
                    Shockwave(Vec3(self.x, get_ground_y(self.x, self.z), self.z), max_radius=20.0 if self.enraged else 18.0, speed=22.0, damage=self.damage)
                    player.add_shake(0.24, 0.07)
                    if distance(self.position, player.position) < 4.5:
                        player.take_damage(self.damage + 6)

            elif self.current_skill == 'leap_slam':
                t = clamp(1.0 - self.exec_timer / max(0.01, self.exec_duration), 0.0, 1.0)
                self.x = lerp(self.leap_start.x, self.leap_target.x, t)
                self.z = lerp(self.leap_start.z, self.leap_target.z, t)
                self.y = lerp(self.leap_start.y, self.leap_target.y, t) + math.sin(t * math.pi) * 6.5
                if self.exec_timer <= 0:
                    fx, fz = find_nearest_free_pos(self.leap_target.x, self.leap_target.z, self.move_radius + 0.5)
                    self.x, self.z, self.y = fx, fz, get_ground_y(fx, fz)
                    self.steer_lock_timer = 0.0
                    Shockwave(self.position, max_radius=24.0 if self.enraged else 22.0, speed=22.0, damage=self.damage)
                    player.add_shake(0.26, 0.08)
                    if distance(self.position, player.position) < 4.5:
                        player.take_damage(self.damage + 8)

            elif self.current_skill == 'shockwave' and self.second_wave_pending and self.exec_timer <= 0.25:
                self.second_wave_pending = False
                Shockwave(self.position, max_radius=50.0, speed=23.0, damage=self.damage)
                player.add_shake(0.22, 0.06)

            if self.exec_timer <= 0:
                self.ai_state = 'chase'
                self.skill_color_key = None
                self.core_orb.scale = 1.0
                base_cd = random.uniform(0.75, 1.25) if self.enraged else random.uniform(1.6, 2.3)
                if self.variant == 'dreadlord':
                    base_cd *= 1.18
                self.skill_cd = base_cd * self.tier_cd_mult


# ================= 5. 战利品、宝箱搜索、金币、商店祭坛、传送门 =================
class GoldCoin(Entity):
    def __init__(self, pos, value=10):
        super().__init__(model='cube', color=color.gold, position=pos, scale=(0.30, 0.30, 0.09))
        self.value = value
        self.alive = True
        state.coins.append(self)

    def step(self, dt):
        if not self.alive:
            return False
        self.rotation_y += 180 * dt
        d = distance(self.position, player.position + Vec3(0, 0.8, 0))
        if d < 6.5:
            pv = (player.position + Vec3(0, 0.8, 0)) - self.position
            if pv.length() > 0.01:
                self.position += pv.normalized() * 15.0 * dt
        if d < 1.4:
            player.gold += self.value
            self.alive = False
            update_hud()
            return False
        return True


class LootItem(Entity):
    def __init__(self, start_pos, target_pos, kind='gold', value=40):
        super().__init__(position=start_pos)
        self.kind = kind
        self.value = value
        self.alive = True
        self.base_y = target_pos.y + 0.28
        self.age = 0.0
        self.visual = Entity(parent=self)
        if kind == 'gold':
            Entity(parent=self.visual, model='cube', color=color.gold, scale=(0.48, 0.26, 0.34))
            Entity(parent=self.visual, model='cube', color=color.yellow, scale=(0.24, 0.14, 0.22), position=(0, 0.16, 0))
            self.label = Text(parent=self, text=f'金币袋 +{value} [E拾取]', y=0.85, scale=4.8, origin=(0, 0), color=color.gold, billboard=True)
        else:
            Entity(parent=self.visual, model='cube', color=color.rgb32(225, 38, 62), scale=(0.28, 0.38, 0.28))
            Entity(parent=self.visual, model='cube', color=color.white, scale=(0.14, 0.14, 0.14), position=(0, 0.24, 0))
            self.label = Text(parent=self, text='急救血瓶 (+15%上限) [E拾取]', y=0.85, scale=4.8, origin=(0, 0), color=color.lime, billboard=True)
        state.loot_items.append(self)
        self.animate_position(Vec3(target_pos.x, self.base_y, target_pos.z), duration=0.28, curve=curve.out_quad)

    def step(self, dt):
        if not self.alive:
            return False
        self.age += dt
        self.visual.rotation_y += 95 * dt
        if self.age > 0.3:
            self.y = self.base_y + math.sin(self.age * 3.5) * 0.06
        return True

    def pickup(self):
        if not self.alive:
            return
        self.alive = False
        pos = Vec3(self.position)
        if self.kind == 'gold':
            player.gold += self.value
            spawn_sparks(pos + Vec3(0, 0.2, 0), color.gold, 5)
            show_banner(f'拾取宝箱金币 +{self.value}！', color.gold, 1.8)
        else:
            player.potions += 1
            spawn_sparks(pos + Vec3(0, 0.2, 0), color.lime, 5)
            show_banner(f'拾取急救血瓶 x1！（当前持有: {player.potions}，按 [F] 回复15%上限）', color.lime, 2.2)
        if self in state.loot_items:
            state.loot_items.remove(self)
        kill_entity_safe(self)
        update_hud()


def get_safe_drop_pos(origin, angle_rad, dist=1.5):
    tx, tz = origin.x + math.cos(angle_rad) * dist, origin.z + math.sin(angle_rad) * dist
    gx, gz = world_to_grid(tx, tz)
    if 0 <= gx < state.grid_size and 0 <= gz < state.grid_size and state.grid[gx][gz] == 0:
        return Vec3(tx, get_ground_y(tx, tz), tz)
    return Vec3(origin.x, get_ground_y(origin.x, origin.z), origin.z)


class Chest(Entity):
    def __init__(self, pos):
        super().__init__(position=Vec3(pos.x, get_ground_y(pos.x, pos.z), pos.z))
        self.opened = False
        self.search_duration = 1.25
        self.base = Entity(parent=self, model='cube', color=color.rgb32(115, 70, 35), scale=(1.2, 0.7, 0.9), position=(0, 0.35, 0))
        self.lid = Entity(parent=self, model='cube', color=color.gold, scale=(1.24, 0.2, 0.94), position=(0, 0.78, 0))
        self.label = Text(parent=self, text='战利品宝箱 [E搜索]', y=1.55, scale=5.2, origin=(0, 0), color=color.gold, billboard=True)
        state.chests.append(self)

    def start_search(self):
        if not self.opened and player.searching_chest is not self:
            player.searching_chest = self
            player.search_timer = 0.0

    def finish_search(self):
        if self.opened:
            return
        self.opened = True
        self.label.enabled = False
        self.lid.animate_rotation_x(-65, duration=0.25)
        self.lid.animate_y(1.0, duration=0.25)

        to_p = Vec3(player.x - self.x, 0, player.z - self.z)
        base_ang = math.atan2(to_p.z, to_p.x) if to_p.length() > 0.1 else 0.0
        roll = random.random()
        if roll < 0.45:
            drops = [('gold', random.randint(35, 65)), ('potion', 15)]
        elif roll < 0.75:
            drops = [('gold', random.randint(45, 80))]
        else:
            drops = [('potion', 15), ('potion', 15)] if random.random() < 0.4 else [('potion', 15)]

        start_p = self.position + Vec3(0, 0.85, 0)
        for i, (dkind, dval) in enumerate(drops):
            ang = base_ang + (i - (len(drops) - 1) * 0.5) * 0.85
            LootItem(start_p, get_safe_drop_pos(self.position, ang, dist=1.55), kind=dkind, value=dval)

        spawn_sparks(self.position + Vec3(0, 1.0, 0), color.gold, 6)
        show_banner('搜索完成！物资已掉落地面（按 [E] 拾取，血瓶按 [F] 回血15%）', color.cyan, 2.5)
        update_hud()


class ShopShrine(Entity):
    def __init__(self, pos):
        super().__init__(position=pos)
        Entity(parent=self, model='cube', color=color.rgb32(40, 90, 130), scale=(1.4, 1.3, 1.4), position=(0, 0.65, 0), collider='box')
        self.orb = Entity(parent=self, model='cube', color=color.cyan, scale=0.6, position=(0, 1.85, 0), rotation=(35, 45, 0))
        Text(parent=self, text='商店 [E]', y=2.7, scale=6, origin=(0, 0), color=color.cyan, billboard=True)


class ExitPortal(Entity):
    def __init__(self, pos, unlocked=False):
        super().__init__(position=Vec3(pos.x, get_ground_y(pos.x, pos.z), pos.z))
        self.unlocked = unlocked
        self.frame = Entity(parent=self, model='cube', color=color.dark_gray, scale=(2.2, 3.2, 0.4), position=(0, 1.6, 0))
        self.core = Entity(parent=self, model='cube', color=color.lime if unlocked else color.rgb32(120, 30, 60), scale=(1.5, 2.5, 0.5), position=(0, 1.6, 0))
        self.label = Text(parent=self, text='撤离传送门开启 [E]' if unlocked else '击败BOSS解锁撤离门', y=3.6, scale=6, origin=(0, 0), color=color.lime if unlocked else color.red, billboard=True)


def check_room_clear(room_id):
    if room_id is None or room_id not in state.rooms:
        return
    room = state.rooms[room_id]
    if room.get('chest_spawned'):
        return
    if sum(1 for e in state.enemies if e.alive and getattr(e, 'room_id', None) == room_id) == 0:
        room['chest_spawned'] = True
        for cpos in room['chest_positions']:
            Chest(cpos)
            spawn_sparks(cpos + Vec3(0, 1.0, 0), color.gold, 8)
        show_banner('区域怪物已清空！战利品宝箱已出现！（靠近按 [E] 搜索）', color.gold, 3.2)


def check_portal_unlock():
    if state.portal and not state.portal.unlocked and (not state.is_boss_floor or state.boss is None or not state.boss.alive):
        state.portal.unlocked = True
        state.portal.core.color = color.lime
        state.portal.label.text = '撤离传送门开启 [E]'
        state.portal.label.color = color.lime
        show_banner('撤离传送门已解锁！', color.lime)


# ================= 6. 地牢生成（多岔路口图 + 小地图构建） =================
def greedy_merge_rectangles(grid_size, match_fn):
    visited = [[False] * grid_size for _ in range(grid_size)]
    rects = []
    for x in range(grid_size):
        for z in range(grid_size):
            if visited[x][z] or not match_fn(x, z):
                continue
            w = 1
            while x + w < grid_size and not visited[x + w][z] and match_fn(x + w, z):
                w += 1
            d = 1
            can_expand = True
            while z + d < grid_size and can_expand:
                for ix in range(x, x + w):
                    if visited[ix][z + d] or not match_fn(ix, z + d):
                        can_expand = False
                        break
                if can_expand:
                    d += 1
            for ix in range(x, x + w):
                for iz in range(z, z + d):
                    visited[ix][iz] = True
            rects.append((x, z, w, d))
    return rects


def emit_merged_terrain(grid_size, floor_h, grid, base_floor_col, wall_range, wall_h, threat=0.0):
    for h in sorted(set(floor_h[x][z] for x in range(grid_size) for z in range(grid_size) if grid[x][z] == 0)):
        col = base_floor_col if h == 0.0 else color.rgb32(
            max(15, int(base_floor_col.r * 255) + int(h * 7)),
            max(12, int(base_floor_col.g * 255) + int(h * 7)),
            max(12, int(base_floor_col.b * 255) + int(h * 7))
        )
        for x0, z0, w, d in greedy_merge_rectangles(grid_size, lambda x, z, hh=h: grid[x][z] == 0 and floor_h[x][z] == hh):
            Entity(parent=level_root, model='cube', color=col, texture='white_cube', texture_scale=(w * 2, d * 2),
                   scale=(w * CELL_SIZE, 5.0, d * CELL_SIZE), position=((x0 + (w - 1) * 0.5) * CELL_SIZE, h - 2.5, (z0 + (d - 1) * 0.5) * CELL_SIZE), collider='box')

    wall_needed = [[grid[x][z] == 1 and any(0 <= x + dx < grid_size and 0 <= z + dz < grid_size and grid[x + dx][z + dz] == 0 for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))) for z in range(grid_size)] for x in range(grid_size)]
    w_min, w_max = wall_range
    for x0, z0, w, d in greedy_merge_rectangles(grid_size, lambda x, z: wall_needed[x][z]):
        shade = random.randint(w_min, w_max)
        wr = clamp(int(shade + threat * 42), 20, 145)
        wg = clamp(int((shade - 4) * (1.0 - threat * 0.58)), 14, 110)
        wb = clamp(int((shade + 10) * (1.0 - threat * 0.62)), 14, 120)
        Entity(parent=level_root, model='cube', texture='brick', texture_scale=(max(w, d) * 2, 3),
               color=color.rgb32(wr, wg, wb), scale=(w * CELL_SIZE, wall_h + 4.0, d * CELL_SIZE),
               position=((x0 + (w - 1) * 0.5) * CELL_SIZE, wall_h * 0.5 - 2.0, (z0 + (d - 1) * 0.5) * CELL_SIZE), collider='box')


def clear_level():
    for lr in (state.enemies, state.chests, state.loot_items, state.coins, state.doors, state.projectiles, state.enemy_projectiles, state.sparks, state.shockwaves, state.orbital_strikes, state.dynamic_zones, state.seraph_idols):
        for item in list(lr):
            kill_entity_safe(item)
        lr.clear()
    if state.weakness_lamp:
        kill_entity_safe(state.weakness_lamp)
        state.weakness_lamp = None
    if state.portal:
        kill_entity_safe(state.portal)
    if state.shop_shrine:
        kill_entity_safe(state.shop_shrine)
    for child in list(level_root.children):
        kill_entity_safe(child)
    state.rooms.clear()
    state.hazards.clear()
    state.pillars.clear()
    state.obstacle_boxes.clear()
    state.obstacle_grid.clear()
    state.combat_rooms.clear()
    state.explored = []
    state.boss = None
    state.boss_activated = False
    state.boss_gate_door = None
    boss_ui_group.enabled = False
    boss_warn_text.text = ''
    if 'player' in globals():
        player.cancel_search()


def pick_enemy_kind(floor_num):
    if floor_num >= 6 or state.bosses_killed >= 2:
        return random.choices(['skeleton', 'riot_shield', 'armored', 'mage', 'blind_mage', 'healer', 'warden'], weights=[0.12, 0.21, 0.22, 0.14, 0.13, 0.11, 0.07], k=1)[0]
    if state.bosses_killed > 0 or floor_num >= 4:
        return random.choices(['skeleton', 'riot_shield', 'armored', 'mage', 'blind_mage', 'healer'], weights=[0.18, 0.21, 0.21, 0.14, 0.13, 0.13], k=1)[0]
    if floor_num >= 2:
        return random.choices(['skeleton', 'mage', 'blind_mage', 'healer'], weights=[0.42, 0.24, 0.19, 0.15], k=1)[0]
    return random.choices(['skeleton', 'mage', 'healer'], weights=[0.60, 0.28, 0.12], k=1)[0]


def add_obstacle(px, pz, sx, sy, sz, pos_y, col, tex='brick'):
    Entity(parent=level_root, model='cube', texture=tex, color=col, scale=(sx, sy, sz), position=(px, pos_y, pz), collider='box')
    state.pillars.append((px, pz, sx * 0.5, sz * 0.5, pos_y + sy * 0.5))
    register_obstacle_box(px, pz, sx, sy, sz, pos_y)


def rot_offset(ox, oz, rot_k=0, flip_x=False):
    if flip_x:
        ox = -ox
    for _ in range(rot_k % 4):
        ox, oz = -oz, ox
    return ox, oz


def rot_size(sx, sz, rot_k=0):
    return (sz, sx) if (rot_k % 2 == 1) else (sx, sz)


def add_stair_ramp(cx, cz, dx_dir, dz_dir, steps, step_w, step_d, step_h, base_y, col):
    for s in range(steps):
        h = base_y + (s + 1) * step_h
        px = cx + dx_dir * (s * step_d)
        pz = cz + dz_dir * (s * step_d)
        sx, sz = (step_d, step_w) if abs(dx_dir) > 0 else (step_w, step_d)
        add_obstacle(px, pz, sx, max(0.4, h - base_y + 0.3), sz, (base_y + h) * 0.5 - 0.15, col, tex='white_cube')


def add_cover_crate(px, pz, base_y, sc=1.0):
    s = random.uniform(1.3, 1.85) * sc
    add_obstacle(px, pz, s, s, s, base_y + s * 0.5, color.rgb32(122, 86, 52), tex='brick')


def carve_corridor_clean(grid, x1, z1, x2, z2):
    """先沿起点房间内短轴微调，再沿主轴直线打通，保证门洞对齐与岔路口清晰。"""
    cx, cz = x1, z1
    if abs(x2 - x1) >= abs(z2 - z1):
        while cz != z2:
            grid[cx][cz] = 0
            cz += 1 if z2 > cz else -1
        while cx != x2:
            grid[cx][cz] = 0
            cx += 1 if x2 > cx else -1
    else:
        while cx != x2:
            grid[cx][cz] = 0
            cx += 1 if x2 > cx else -1
        while cz != z2:
            grid[cx][cz] = 0
            cz += 1 if z2 > cz else -1
    grid[x2][z2] = 0


def build_boss_floor(floor_num):
    state.is_boss_floor = True
    state.boss_activated = False
    grid_size = state.grid_size = 24
    arena_span = grid_size * CELL_SIZE
    map_center = (grid_size - 1) * CELL_SIZE * 0.5
    boss_wall_h = 11.5
    threat = clamp((floor_num - 1) / 15.0, 0.0, 1.0)

    scene.fog_color = window.color = lerp(color.rgb32(28, 10, 16), color.rgb32(52, 6, 10), threat)
    scene.fog_density = (30, 150)

    state.grid = [[1 for _ in range(grid_size)] for _ in range(grid_size)]
    state.floor_h = [[0.0 for _ in range(grid_size)] for _ in range(grid_size)]

    # 南侧前哨商店小房间（z=1..4, x=9..13），由门洞 (11, 5) 通往北侧 BOSS 主斗技场（z=6..22, x=1..21）
    for x in range(9, 14):
        for z in range(1, 5):
            state.grid[x][z] = 0
    state.grid[11][5] = 0

    arena_preset = random.choice(['sunken_colosseum', 'lava_crucible', 'twin_catwalks'])
    for x in range(1, 22):
        for z in range(6, 23):
            state.grid[x][z] = 0
            if arena_preset == 'sunken_colosseum':
                dc = max(abs(x - 11), abs(z - 14))
                state.floor_h[x][z] = -2.4 if dc <= 3 else (-1.6 if dc == 4 else (-0.8 if dc == 5 else 0.0))
            elif arena_preset == 'lava_crucible':
                dc = max(abs(x - 11), abs(z - 14))
                state.floor_h[x][z] = 0.7 if dc <= 2 else (-1.4 if (abs(x - 11) >= 5 and abs(z - 14) >= 4) else 0.0)
            else:
                if abs(x - 11) <= 2 and 8 <= z <= 20:
                    state.floor_h[x][z] = -1.6
                elif abs(x - 11) == 3 and 8 <= z <= 20:
                    state.floor_h[x][z] = -0.8

    b_floor_col = lerp(color.rgb32(58, 36, 46), color.rgb32(66, 16, 20), threat)
    emit_merged_terrain(grid_size, state.floor_h, state.grid, b_floor_col, (72, 86), boss_wall_h, threat=threat)
    Entity(parent=level_root, model='cube', color=color.rgb32(18, 10, 14), scale=(arena_span, 1, arena_span), position=(map_center, boss_wall_h + 0.5, map_center))
    Entity(parent=level_root, model='cube', color=color.rgb32(24, 18, 28), scale=(5 * CELL_SIZE, 1, 4 * CELL_SIZE), position=(11 * CELL_SIZE, WALL_HEIGHT + 0.5, 2.5 * CELL_SIZE))
    Entity(parent=level_root, model='cube', texture='brick', color=color.rgb32(82, 58, 66), scale=(CELL_SIZE, boss_wall_h - WALL_HEIGHT + 1.0, CELL_SIZE), position=(11 * CELL_SIZE, WALL_HEIGHT + (boss_wall_h - WALL_HEIGHT + 1.0) * 0.5, 5 * CELL_SIZE), collider='box')
    register_obstacle_box(11 * CELL_SIZE, 5 * CELL_SIZE, CELL_SIZE, boss_wall_h - WALL_HEIGHT + 1.0, CELL_SIZE, WALL_HEIGHT + (boss_wall_h - WALL_HEIGHT + 1.0) * 0.5)

    arena_cx, arena_cz = 11 * CELL_SIZE, 14 * CELL_SIZE
    state.arena_bounds = (9.0, 101.0, 34.0, 106.0, arena_cx, arena_cz)
    col_p = lerp(color.rgb32(95, 58, 68), color.rgb32(115, 28, 32), threat)
    plat_c = color.rgb32(72, 62, 84)

    if arena_preset == 'sunken_colosseum':
        for ox, oz in ((-18, -18), (18, -18), (-18, 18), (18, 18)):
            add_obstacle(arena_cx + ox, arena_cz + oz, 3.5, boss_wall_h + 4, 3.5, boss_wall_h * 0.5 - 2.0, col_p)
        for side_x in (-28, 28):
            add_obstacle(arena_cx + side_x, arena_cz, 6.5, 2.4, 10.0, 0.4, plat_c, tex='white_cube')
            add_obstacle(arena_cx + side_x + (-4.4 if side_x > 0 else 4.4), arena_cz, 2.4, 1.2, 4.0, -0.2, color.rgb32(88, 80, 98), tex='white_cube')
    elif arena_preset == 'lava_crucible':
        for sx in (-1, 1):
            for sz in (-1, 1):
                lx, lz = arena_cx + sx * 29.5, arena_cz + sz * 25.0
                Entity(parent=level_root, model='quad', color=color.orange, rotation_x=90, scale=(14.0, 14.0), position=(lx, -1.36, lz))
                state.hazards.append((lx, lz, -1.4, 6.8, 6.8))
                add_obstacle(arena_cx + sx * 15.0, arena_cz + sz * 12.0, 3.2, boss_wall_h + 2, 3.2, boss_wall_h * 0.5 - 1.0, col_p)
        for ox, oz in ((-22, 0), (22, 0), (0, -22), (0, 22)):
            add_obstacle(arena_cx + ox, arena_cz + oz, 5.2, 2.1, 2.4, 1.05, plat_c, tex='brick')
    else:
        for sx in (-1, 1):
            bx = arena_cx + sx * 26.0
            add_obstacle(bx, arena_cz, 6.0, 2.0, 26.0, 1.0, plat_c, tex='white_cube')
            add_stair_ramp(bx, arena_cz - 15.2, 0, -1, 3, 4.6, 2.2, 0.65, 0.0, color.rgb32(92, 84, 108))
            add_stair_ramp(bx, arena_cz + 15.2, 0, 1, 3, 4.6, 2.2, 0.65, 0.0, color.rgb32(92, 84, 108))
        for ox, oz in ((-14, -14), (14, -14), (-14, 14), (14, 14)):
            add_obstacle(arena_cx + ox, arena_cz + oz, 2.8, boss_wall_h + 2, 2.8, boss_wall_h * 0.5 - 1.0, col_p)

    state.combat_rooms.append((8.0, 102.0, 29.5, 107.0))
    state.boss_gate_door = DungeonDoor(11, 5, along_x=False)
    state.boss_trigger_z = 42.0

    player.position = Vec3(11 * CELL_SIZE, 0.8, 2.0 * CELL_SIZE)
    player.rotation_y = 0
    state.shop_shrine = ShopShrine(Vec3(9.6 * CELL_SIZE, 0, 2.5 * CELL_SIZE))
    c1x, c1z = find_nearest_free_pos(arena_cx - 5.5, 100.0, 1.0)
    c2x, c2z = find_nearest_free_pos(arena_cx + 5.5, 100.0, 1.0)
    state.rooms[1] = {'chest_positions': [Vec3(c1x, 0, c1z), Vec3(c2x, 0, c2z)], 'chest_spawned': False}

    boss_variants = ['seraph', 'dreadlord', 'void_weaver']
    boss_variant = boss_variants[((floor_num // 3) - 1) % len(boss_variants)]
    bx, bz = find_nearest_free_pos(arena_cx, arena_cz + 12.0, 1.8)
    MegaBoss(Vec3(bx, 0, bz), variant=boss_variant, room_id=1)

    if boss_variant == 'seraph':
        for i in range(8):
            ang = i * (math.pi * 2 / 8.0)
            ix = clamp(arena_cx + math.cos(ang) * 35.0, 11.0, 99.0)
            iz = clamp(arena_cz + math.sin(ang) * 27.0, 36.0, 104.0)
            SeraphIdol(Vec3(ix, 0, iz))
    elif boss_variant == 'dreadlord':
        # 进门 (z=25) 对面的北侧墙壁正中 (z=112.5)，略微前移 0.65 以贴墙显眼
        BossWeaknessLamp(Vec3(arena_cx, 4.8, 22.5 * CELL_SIZE - 0.65))

    px, pz = find_nearest_free_pos(arena_cx, 105.0, 1.2)
    state.portal = ExitPortal(Vec3(px, 0, pz), unlocked=False)

    state.explored = [[False] * grid_size for _ in range(grid_size)]
    reveal_fog_around_player(force=True)
    rebuild_minimap_static()
    if boss_variant == 'seraph':
        show_banner(f'第 {floor_num} 层：BOSS 前哨商店 — 提示：场地四周有8座回血神像，用枪打爆神灯可重创BOSS 5%血量！', color.gold, 4.2)
    elif boss_variant == 'dreadlord':
        show_banner(f'第 {floor_num} 层：BOSS 前哨商店 — 提示：用枪击中对面墙变色灯且颜色与BOSS胸口一致可瘫痪BOSS 5秒！', color.gold, 4.2)
    else:
        show_banner(f'第 {floor_num} 层：BOSS 前哨商店 — 请提前买好血瓶与弹匣，踏入战场将锁死退路！', color.gold, 3.8)
    update_hud()


def build_normal_floor(floor_num):
    state.is_boss_floor = False
    state.boss_activated = False
    biome = BIOMES[(floor_num - 1) % len(BIOMES)]
    threat = clamp((floor_num - 1) / 14.0, 0.0, 1.0)

    fog_col = lerp(biome['fog'], color.rgb32(44, 6, 10), threat * 0.88)
    floor_col = lerp(biome['floor'], color.rgb32(62, 18, 22), threat * 0.82)
    scene.fog_color = window.color = fog_col
    scene.fog_density = (24, 130)

    # 随机楼层体量与布局：精简（3~4区域）、标准（5~6区域）、庞大（6~8区域）
    archetype = random.choices(['compact', 'medium', 'large'], weights=[0.35, 0.40, 0.25], k=1)[0]
    if archetype == 'compact':
        slot_xs, slot_zs = [5, 17, 29], [5, 17, 29]
        grid_size = 36
        target_rooms = random.randint(3, 4)
    elif archetype == 'medium':
        slot_xs, slot_zs = [5, 17, 29], [5, 17, 29]
        grid_size = 36
        target_rooms = random.randint(5, 6)
    else:
        slot_xs, slot_zs = [5, 16, 27, 38], [5, 17, 29]
        grid_size = 44
        target_rooms = random.randint(6, 8)

    cols, rows = len(slot_xs), len(slot_zs)
    state.grid_size = grid_size
    state.grid = [[1 for _ in range(grid_size)] for _ in range(grid_size)]
    state.floor_h = [[0.0 for _ in range(grid_size)] for _ in range(grid_size)]

    start_slot = random.choice([(0, 0), (cols - 1, 0), (0, rows - 1), (cols - 1, rows - 1)])
    selected = [start_slot]
    edges = []
    while len(selected) < target_rooms:
        frontier = []
        for s in selected:
            for dsx, dsz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ns = (s[0] + dsx, s[1] + dsz)
                if 0 <= ns[0] < cols and 0 <= ns[1] < rows and ns not in selected:
                    frontier.append((s, ns))
        if not frontier:
            break
        u, v = random.choice(frontier)
        selected.append(v)
        edges.append((u, v))

    candidate_loops = []
    for i in range(len(selected)):
        for j in range(i + 1, len(selected)):
            a, b = selected[i], selected[j]
            if abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 and (a, b) not in edges and (b, a) not in edges:
                candidate_loops.append((a, b))
    if candidate_loops and len(selected) >= 4:
        for edge in random.sample(candidate_loops, k=min(len(candidate_loops), random.randint(1, 2))):
            edges.append(edge)

    adj = {s: [] for s in selected}
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)

    bfs_dist = {start_slot: 0}
    queue = [start_slot]
    while queue:
        cur = queue.pop(0)
        for nxt in adj[cur]:
            if nxt not in bfs_dist:
                bfs_dist[nxt] = bfs_dist[cur] + 1
                queue.append(nxt)
    end_slot = max(selected[1:], key=lambda s: (bfs_dist.get(s, 0), abs(s[0] - start_slot[0]) + abs(s[1] - start_slot[1])))
    ordered_slots = [start_slot] + [s for s in selected if s not in (start_slot, end_slot)] + [end_slot]

    room_styles = [
        'tiered_citadel', 'sunken_arena', 'lava_gauntlet', 'trench_labyrinth',
        'sniper_bastion', 'pillar_colonnade', 'catwalk_overpass', 'ruined_courtyard',
    ]
    room_specs = []
    for i, s in enumerate(ordered_slots):
        cx, cz = slot_xs[s[0]], slot_zs[s[1]]
        if i == 0:
            room_specs.append((cx, cz, 2, 'safe', 'square', 0, False))
        elif i == len(ordered_slots) - 1:
            style = random.choice(['tiered_citadel', 'sunken_arena', 'sniper_bastion', 'pillar_colonnade', 'catwalk_overpass'])
            shape = random.choice(['square', 'chamfered'])
            room_specs.append((cx, cz, 3, style, shape, random.randint(0, 3), random.choice((False, True))))
        else:
            rad = 3 if len(adj[s]) >= 3 else random.choice([2, 3])
            style = random.choice(room_styles)
            shape = random.choices(['square', 'chamfered', 'alcove_cross'], weights=[0.45, 0.35, 0.20], k=1)[0] if rad == 3 else 'square'
            room_specs.append((cx, cz, rad, style, shape, random.randint(0, 3), random.choice((False, True))))

    for cx, cz, rad, style, shape, rot_k, flip_x in room_specs:
        for dx in range(-rad, rad + 1):
            for dz in range(-rad, rad + 1):
                if shape == 'chamfered' and abs(dx) == rad and abs(dz) == rad:
                    continue
                if shape == 'alcove_cross' and abs(dx) >= rad - 1 and abs(dz) >= rad - 1:
                    continue
                gx, gz = cx + dx, cz + dz
                if not (1 <= gx < grid_size - 1 and 1 <= gz < grid_size - 1):
                    continue
                state.grid[gx][gz] = 0
                is_door_axis = (dx == 0 or dz == 0) and (abs(dx) >= rad or abs(dz) >= rad)
                if is_door_axis:
                    state.floor_h[gx][gz] = 0.0
                    continue
                if style == 'sunken_arena':
                    d = max(abs(dx), abs(dz))
                    state.floor_h[gx][gz] = (-2.4 if d <= 1 else (-1.6 if d == 2 else -0.8)) if rad >= 3 else (-1.5 if d == 0 else (-0.75 if d == 1 else 0.0))
                elif style == 'tiered_citadel':
                    d = max(abs(dx), abs(dz))
                    state.floor_h[gx][gz] = (0.75 if d <= 1 else (-0.75 if d == 2 else 0.0)) if rad >= 3 else (0.7 if d == 0 else 0.0)
                elif style == 'trench_labyrinth':
                    rx, rz = rot_offset(dx, dz, rot_k, flip_x)
                    if (abs(rx) == 1 and abs(rz) <= rad - 1) or (rz == 0 and abs(rx) <= rad - 1):
                        state.floor_h[gx][gz] = -1.45
                elif style == 'catwalk_overpass':
                    rx, _ = rot_offset(dx, dz, rot_k, flip_x)
                    if abs(rx) == 1 and abs(dx) < rad and abs(dz) < rad:
                        state.floor_h[gx][gz] = -1.2

    for a, b in edges:
        x1, z1 = slot_xs[a[0]], slot_zs[a[1]]
        x2, z2 = slot_xs[b[0]], slot_zs[b[1]]
        carve_corridor_clean(state.grid, x1, z1, x2, z2)

    total_span = grid_size * CELL_SIZE
    co = (grid_size - 1) * CELL_SIZE * 0.5
    Entity(parent=level_root, model='cube', color=lerp(color.rgb32(20, 18, 28), color.rgb32(34, 8, 12), threat), scale=(total_span, 1, total_span), position=(co, WALL_HEIGHT + 0.5, co))
    emit_merged_terrain(grid_size, state.floor_h, state.grid, floor_col, biome['wall'], WALL_HEIGHT, threat=threat)

    placed_doors = set()
    for idx in range(1, len(room_specs)):
        cx, cz, rad, _, _, _, _ = room_specs[idx]
        ring = rad + 1
        for x in range(cx - rad, cx + rad + 1):
            for z in (cz - ring, cz + ring):
                if 0 < x < grid_size - 1 and 0 < z < grid_size - 1 and state.grid[x][z] == 0 and (x, z) not in placed_doors and state.grid[x - 1][z] == 1 and state.grid[x + 1][z] == 1:
                    placed_doors.add((x, z))
                    DungeonDoor(x, z, along_x=False)
        for z in range(cz - rad, cz + rad + 1):
            for x in (cx - ring, cx + ring):
                if 0 < x < grid_size - 1 and 0 < z < grid_size - 1 and state.grid[x][z] == 0 and (x, z) not in placed_doors and state.grid[x][z - 1] == 1 and state.grid[x][z + 1] == 1:
                    placed_doors.add((x, z))
                    DungeonDoor(x, z, along_x=True)

    sx, sz = room_specs[0][0] * CELL_SIZE, room_specs[0][1] * CELL_SIZE
    player.position = Vec3(sx, 0.8, sz)
    state.shop_shrine = ShopShrine(Vec3(sx + 4.0, 0, sz + 4.0))

    extra_mobs = min(8, (floor_num - 1) // 2)
    pillar_col = lerp(color.rgb32(90, 84, 102), color.rgb32(115, 28, 32), threat)
    stone_col = lerp(color.rgb32(76, 72, 92), color.rgb32(94, 34, 38), threat)
    accent_col = color.cyan if biome['name'] == '远古墓穴' else (color.orange if biome['name'] == '熔岩地库' else color.magenta)

    for idx in range(1, len(room_specs)):
        cx, cz, rad, style, shape, rot_k, flip_x = room_specs[idx]
        wx, wz = cx * CELL_SIZE, cz * CELL_SIZE
        rw = rad * CELL_SIZE - 2.0
        sc = 1.0 if rad >= 3 else 0.68
        state.combat_rooms.append((wx - rw, wx + rw, wz - rw, wz + rw))
        is_end = (idx == len(room_specs) - 1)

        def place_r(ox, oz, sx_o, sy_o, sz_o, pos_y, col, tex='brick'):
            rx, rz = rot_offset(ox * sc, oz * sc, rot_k, flip_x)
            rsx, rsz = rot_size(sx_o, sz_o, rot_k)
            add_obstacle(wx + rx, wz + rz, rsx, sy_o, rsz, pos_y, col, tex=tex)

        if style == 'lava_gauntlet':
            lava_variant = random.choice(['island_hops', 'twin_canals', 'cross_moat'])
            if lava_variant == 'island_hops':
                lava_s = 15.5 * sc
                Entity(parent=level_root, model='quad', color=color.orange, rotation_x=90, scale=(lava_s, lava_s), position=(wx, 0.03, wz))
                state.hazards.append((wx, wz, 0.0, lava_s * 0.48, lava_s * 0.48))
                for ox, oz in ((-5.0, 0), (5.0, 0), (0, -5.0), (0, 5.0), (0, 0), (-3.8, -3.8), (3.8, 3.8)):
                    place_r(ox, oz, 2.7, 1.1, 2.7, 0.55, stone_col, tex='white_cube')
            elif lava_variant == 'twin_canals':
                for sgn in (-1, 1):
                    rx, rz = rot_offset(sgn * 5.2 * sc, 0, rot_k, flip_x)
                    hsx, hsz = rot_size(3.6 * sc, 18.0 * sc, rot_k)
                    Entity(parent=level_root, model='quad', color=color.orange, rotation_x=90, scale=(hsx, hsz), position=(wx + rx, 0.03, wz + rz))
                    state.hazards.append((wx + rx, wz + rz, 0.0, hsx * 0.48, hsz * 0.48))
                    place_r(sgn * 5.2, 0, 3.8, 1.0, 3.8, 0.5, stone_col, tex='white_cube')
                place_r(0, -4.5, 2.4, 2.2, 2.4, 1.1, pillar_col)
                place_r(0, 4.5, 2.4, 2.2, 2.4, 1.1, pillar_col)
            else:
                ring_s = 15.0 * sc
                Entity(parent=level_root, model='quad', color=color.orange, rotation_x=90, scale=(ring_s, ring_s), position=(wx, 0.03, wz))
                state.hazards.append((wx, wz, 0.0, ring_s * 0.48, ring_s * 0.48))
                place_r(0, 0, 6.2 * sc, 1.1, 6.2 * sc, 0.55, stone_col, tex='white_cube')
                for ox, oz in ((-6.2, 0), (6.2, 0), (0, -6.2), (0, 6.2)):
                    place_r(ox, oz, 2.8, 1.1, 2.8, 0.55, stone_col, tex='white_cube')

        elif style == 'tiered_citadel':
            place_r(0, 0, 5.4 * sc, 1.4, 5.4 * sc, 0.7, stone_col, tex='white_cube')
            for ox, oz in ((-4.8, 0), (4.8, 0)):
                rx, rz = rot_offset(ox * sc, oz * sc, rot_k, flip_x)
                dx_s, dz_s = rot_offset(-1 if ox < 0 else 1, 0, rot_k, flip_x)
                add_stair_ramp(wx + rx, wz + rz, -dx_s, -dz_s, 2, 2.8, 1.8, 0.65, -0.7, color.rgb32(95, 90, 112))
            for ox, oz in ((-7.5, -7.5), (7.5, 7.5)):
                place_r(ox, oz, 3.2, 3.0, 1.6, 1.5, pillar_col)
            add_cover_crate(wx + rot_offset(3.5 * sc, -6.5 * sc, rot_k, flip_x)[0], wz + rot_offset(3.5 * sc, -6.5 * sc, rot_k, flip_x)[1], 0.0, sc)

        elif style == 'sunken_arena':
            pattern = random.choice(['corners', 'ring', 'diagonal'])
            po = 6.2 * sc
            coords = ((-po, -po), (po, -po), (-po, po), (po, po)) if pattern == 'corners' else (
                ((-7.5, 0), (7.5, 0), (0, -7.5), (0, 7.5)) if pattern == 'ring' else ((-6.5, -6.5), (6.5, 6.5), (-6.5, 6.5), (6.5, -6.5))
            )
            for ox, oz in coords:
                place_r(ox, oz, 2.1, 4.6, 2.1, 0.7, pillar_col)
            place_r(0, 3.8, 4.2 * sc, 1.6, 1.3, -1.6, stone_col)
            place_r(0, -3.8, 4.2 * sc, 1.6, 1.3, -1.6, stone_col)

        elif style == 'trench_labyrinth':
            for ox, oz, sx_o, sz_o in ((-5.5, -4.5, 5.2, 1.5), (5.5, 4.5, 5.2, 1.5), (-5.5, 4.5, 1.5, 5.2), (5.5, -4.5, 1.5, 5.2)):
                place_r(ox, oz, sx_o * sc, 2.4, sz_o * sc, 1.2, pillar_col)
            place_r(0, 0, 3.6 * sc, 1.2, 3.6 * sc, -0.8, stone_col, tex='white_cube')
            for ox, oz in ((-8.2, 0), (8.2, 0)):
                rx, rz = rot_offset(ox * sc, oz * sc, rot_k, flip_x)
                add_cover_crate(wx + rx, wz + rz, get_ground_y(wx + rx, wz + rz), sc)

        elif style == 'sniper_bastion':
            sd = 8.4 * sc
            for side in (-1, 1):
                rx, rz = rot_offset(side * sd, 0, rot_k, flip_x)
                rsx, rsz = rot_size(4.2 * sc, 7.6 * sc, rot_k)
                add_obstacle(wx + rx, wz + rz, rsx, 2.1, rsz, 1.05, stone_col, tex='white_cube')
                dx_s, dz_s = rot_offset(-side, 0, rot_k, flip_x)
                add_stair_ramp(wx + rx + dx_s * 3.1 * sc, wz + rz + dz_s * 3.1 * sc, -dx_s, -dz_s, 3, 2.8, 1.4, 0.68, 0.0, color.rgb32(100, 96, 118))
            for ox, oz in ((0, -5.8), (0, 5.8)):
                place_r(ox, oz, 2.2, WALL_HEIGHT, 2.2, WALL_HEIGHT * 0.5, pillar_col)

        elif style == 'pillar_colonnade':
            for ox in (-6.8, 6.8):
                for oz in (-6.8, 0.0, 6.8):
                    if ox == 0 or random.random() < 0.85:
                        place_r(ox, oz, 1.9, WALL_HEIGHT, 1.9, WALL_HEIGHT * 0.5, pillar_col)
            place_r(0, 0, 3.8 * sc, 0.9, 3.8 * sc, 0.45, stone_col, tex='white_cube')
            rx, rz = rot_offset(0, 0, rot_k, flip_x)
            Entity(parent=level_root, model='cube', color=accent_col, scale=(1.2, 0.2, 1.2), position=(wx + rx, 0.95, wz + rz))

        elif style == 'catwalk_overpass':
            place_r(0, 0, 4.4 * sc, 2.0, 14.5 * sc, 1.0, stone_col, tex='white_cube')
            for sgn in (-1, 1):
                rx, rz = rot_offset(0, sgn * 8.4 * sc, rot_k, flip_x)
                dx_s, dz_s = rot_offset(0, -sgn, rot_k, flip_x)
                add_stair_ramp(wx + rx, wz + rz, dx_s, dz_s, 3, 3.4 * sc, 1.5, 0.66, 0.0, color.rgb32(98, 94, 118))
            for ox, oz in ((-6.8, -5.0), (6.8, 5.0)):
                place_r(ox, oz, 2.6, 2.2, 1.6, 1.1, pillar_col)

        else:  # ruined_courtyard
            for ox, oz, sx_o, sy_o, sz_o in ((-6.5, -5.0, 4.8, 3.4, 1.5), (6.2, 5.5, 1.5, 3.4, 5.0), (-5.2, 6.2, 4.2, 1.9, 1.5), (5.5, -5.8, 3.6, 1.8, 1.4)):
                place_r(ox, oz, sx_o * sc, sy_o, sz_o * sc, sy_o * 0.5, pillar_col)
            for _ in range(3):
                rx, rz = rot_offset(random.uniform(-6.5, 6.5) * sc, random.uniform(-6.5, 6.5) * sc, rot_k, flip_x)
                if abs(rx) > 1.5 or abs(rz) > 1.5:
                    add_cover_crate(wx + rx, wz + rz, 0.0, sc)
            obx, obz = rot_offset(0, 0, rot_k, flip_x)
            Entity(parent=level_root, model='cube', color=accent_col, scale=(0.9, 3.2, 0.9), position=(wx + obx, 1.6, wz + obz), rotation_y=45)

        pts = [(ox * sc, oz * sc) for ox, oz in ((-10.2, -10.2), (10.2, -10.2), (-10.2, 10.2), (10.2, 10.2), (0, 10.8), (0, -10.8), (-10.8, 0), (10.8, 0), (5.5, 9.8), (-5.5, -9.8), (6.8, -6.8), (-6.8, 6.8))]
        random.shuffle(pts)

        chest_off = 9.5 * sc
        slot_key = ordered_slots[idx]
        is_side_deadend = (not is_end) and len(adj[slot_key]) == 1

        if not is_end:
            c1x, c1z = find_nearest_free_pos(wx - chest_off, wz + chest_off, 1.0, max_search=8.0)
            c_list = [Vec3(c1x, 0, c1z)]
            if is_side_deadend:
                c2x, c2z = find_nearest_free_pos(wx + chest_off, wz - chest_off, 1.0, max_search=8.0)
                c_list.append(Vec3(c2x, 0, c2z))
            state.rooms[idx] = {'chest_positions': c_list, 'chest_spawned': False}
            base_c = random.randint(2, 3) if rad == 2 else random.randint(3, 4)
            count = min(len(pts), base_c + extra_mobs // 2)
            for ox, oz in pts[:count]:
                sx_e, sz_e = find_nearest_free_pos(wx + ox, wz + oz, 0.85, max_search=6.5)
                Enemy(Vec3(sx_e, 0, sz_e), kind=pick_enemy_kind(floor_num), room_id=idx)
        else:
            cex, cez = find_nearest_free_pos(wx + chest_off, wz - chest_off, 1.0, max_search=8.0)
            state.rooms[idx] = {'chest_positions': [Vec3(cex, 0, cez)], 'chest_spawned': False}
            px, pz = find_nearest_free_pos(wx, wz, 1.1, max_search=7.5)
            state.portal = ExitPortal(Vec3(px, 0, pz), unlocked=True)
            wx_e, wz_e = find_nearest_free_pos(wx - 5.5, wz - 5.5, 1.05, max_search=7.5)
            Enemy(Vec3(wx_e, 0, wz_e), kind='warden', room_id=idx)
            end_count = min(len(pts), 3 + min(5, (floor_num - 1) // 2))
            for ox, oz in pts[:end_count]:
                sx_e, sz_e = find_nearest_free_pos(wx + ox, wz + oz, 0.85, max_search=6.5)
                Enemy(Vec3(sx_e, 0, sz_e), kind=pick_enemy_kind(floor_num), room_id=idx)

    state.explored = [[False] * grid_size for _ in range(grid_size)]
    reveal_fog_around_player(force=True)
    rebuild_minimap_static()
    next_boss = ((floor_num // 3) + 1) * 3
    evo_msg = f' | 怪物进化 Lv.{state.bosses_killed}' if state.bosses_killed > 0 else ''
    show_banner(f'第 {floor_num} 层：{biome["name"]}{evo_msg}（本层 {len(room_specs)} 区域 | 撤离门已开启，可清房夺宝或直接进下层 | BOSS层:第 {next_boss} 层）', color.white, 3.2)
    update_hud()


def build_floor(floor_num):
    clear_level()
    state.floor = floor_num
    if 'player' in globals():
        player.vy = 0.0
        player.grounded = True
        player.coyote_timer = 0.12
        player.jump_buffer = 0.0
        player.hazard_stacks = 0
        player.hazard_out_timer = 0.0
    build_boss_floor(floor_num) if floor_num % 3 == 0 else build_normal_floor(floor_num)


# ================= 7. HUD、小地图、搜索条、商店与设置 =================
damage_flash = Entity(parent=camera.ui, model='quad', scale=(3, 2), color=color.red, z=0.5, enabled=False)
damage_flash.alpha = 0.0
block_flash = Entity(parent=camera.ui, model='quad', scale=(3, 2), color=color.cyan, z=0.45, enabled=False)
block_flash.alpha = 0.0
heal_flash = Entity(parent=camera.ui, model='quad', scale=(3, 2), color=color.lime, z=0.45, enabled=False)
heal_flash.alpha = 0.0
blind_overlay = Entity(parent=camera.ui, model='quad', scale=(3, 2), color=color.rgb32(235, 235, 250), z=0.4, enabled=False)
blind_overlay.alpha = 0.0

scope_overlay = Entity(parent=camera.ui, enabled=False, z=-0.02)
for pos, scl in [((0, 0.56), (2.2, 0.45)), ((0, -0.56), (2.2, 0.45)), ((-0.68, 0), (0.68, 0.72)), ((0.68, 0), (0.68, 0.72))]:
    Entity(parent=scope_overlay, model='quad', color=color.black, position=pos, scale=scl).alpha = 0.92
Entity(parent=scope_overlay, model='quad', color=color.black, scale=(0.72, 0.003), z=-0.01)
Entity(parent=scope_overlay, model='quad', color=color.black, scale=(0.003, 0.72), z=-0.01)
for tick in (-0.16, -0.08, 0.08, 0.16):
    Entity(parent=scope_overlay, model='quad', color=color.black, scale=(0.025, 0.0025), position=(0, tick), z=-0.01)
    Entity(parent=scope_overlay, model='quad', color=color.black, scale=(0.0025, 0.025), position=(tick, 0), z=-0.01)
Entity(parent=scope_overlay, model='quad', color=color.red, scale=0.008, z=-0.02)
Text(parent=scope_overlay, text='3.2倍战术瞄准镜', position=(0.22, -0.28), origin=(0, 0), scale=1.0, color=color.lime, z=-0.02)

hitmarker_group = Entity(parent=camera.ui, enabled=False, z=-0.05)
hm_line1 = Entity(parent=hitmarker_group, model='quad', color=color.gold, scale=(0.032, 0.004), rotation_z=45)
hm_line2 = Entity(parent=hitmarker_group, model='quad', color=color.gold, scale=(0.032, 0.004), rotation_z=-45)
hitmarker_timer = 0.0
headshot_prompt = Text(text='爆头暴击! x2', position=(0, 0.06), origin=(0, 0), scale=1.25, color=color.red, enabled=False, z=-0.06)
headshot_timer = 0.0

search_ui_group = Entity(parent=camera.ui, enabled=False, z=-0.05)
Entity(parent=search_ui_group, model='quad', scale=(0.38, 0.036), position=(0, -0.25), color=color.dark_gray)
Entity(parent=search_ui_group, model='quad', scale=(0.36, 0.024), position=(0, -0.25), color=color.rgb32(20, 24, 34), z=-0.01)
search_bar_fill = Entity(parent=search_ui_group, model='quad', origin=(-0.5, 0), position=(-0.18, -0.25), scale=(0.001, 0.024), color=color.gold, z=-0.02)
search_text = Text(parent=search_ui_group, text='正在搜索宝箱... 0%', position=(0, -0.215), origin=(0, 0), scale=1.15, color=color.gold)


def trigger_hitmarker(is_headshot=False):
    global hitmarker_timer, headshot_timer
    hitmarker_timer = 0.16 if is_headshot else 0.11
    col = color.red if is_headshot else color.gold
    scl = (0.048, 0.0055) if is_headshot else (0.032, 0.004)
    hm_line1.color = hm_line2.color = col
    hm_line1.scale = hm_line2.scale = scl
    hitmarker_group.enabled = True
    if is_headshot:
        headshot_timer = 0.45
        headshot_prompt.enabled = True


boss_ui_group = Entity(parent=camera.ui, enabled=False, z=-0.04)
Entity(parent=boss_ui_group, model='quad', scale=(0.76, 0.042), position=(0, 0.42), color=color.dark_gray)
Entity(parent=boss_ui_group, model='quad', scale=(0.74, 0.032), position=(0, 0.42), color=color.rgb32(30, 12, 16), z=-0.01)
boss_hp_fill = Entity(parent=boss_ui_group, model='quad', origin=(-0.5, 0), position=(-0.37, 0.42), scale=(0.74, 0.032), color=color.rgb32(220, 30, 60), z=-0.02)
boss_hp_text = Text(parent=boss_ui_group, text='BOSS', position=(0, 0.455), origin=(0, 0), scale=1.2, color=color.gold)
boss_warn_text = Text(text='', position=(0, 0.27), origin=(0, 0), scale=1.9, color=color.red, z=-0.05)


def update_boss_bar():
    if state.boss and state.boss.alive:
        r = clamp(state.boss.hp / max(1, state.boss.max_hp), 0.0, 1.0)
        boss_hp_fill.scale_x = max(0.0001, 0.74 * r)
        boss_hp_text.text = f'{state.boss.title}{" [二阶段狂暴]" if state.boss.enraged else ""}  ({state.boss.hp} / {state.boss.max_hp})'


# ================= 实时战术小地图 =================
MM_BOX_SIZE = 0.27
MM_DRAW_SIZE = 0.245
minimap_root = Entity(parent=camera.ui, position=window.top_right + Vec2(-0.165, -0.165), z=-0.02)
Entity(parent=minimap_root, model='quad', scale=(MM_BOX_SIZE + 0.012, MM_BOX_SIZE + 0.012), color=color.rgb32(65, 85, 115), z=0.05)
Entity(parent=minimap_root, model='quad', scale=(MM_BOX_SIZE, MM_BOX_SIZE), color=Color(0.04, 0.05, 0.09, 0.84), z=0.04)
minimap_floor_mesh_ent = None
minimap_hazard_ent = None
_last_fog_key = None

MM_MARKER_POOL_SIZE = 72
minimap_markers = [Entity(parent=minimap_root, model='quad', scale=0.008, z=-0.01, enabled=False) for _ in range(MM_MARKER_POOL_SIZE)]
minimap_player_dot = Entity(parent=minimap_root, model='quad', color=color.cyan, scale=0.011, z=-0.02)
minimap_player_dir = Entity(parent=minimap_root, model='quad', color=color.white, scale=0.006, z=-0.025)
Text(parent=minimap_root, text='小地图[M] 仅显已探索区域 | 青:我 红:敌 金:箱', position=(0, -MM_BOX_SIZE * 0.5 - 0.018), origin=(0, 0), scale=0.62, color=color.light_gray, z=-0.01)


def world_to_minimap(wx, wz):
    gs = max(1, state.grid_size)
    world_min = -0.5 * CELL_SIZE
    world_span = gs * CELL_SIZE
    nx = (wx - world_min) / world_span - 0.5
    nz = (wz - world_min) / world_span - 0.5
    return clamp(nx * MM_DRAW_SIZE, -MM_DRAW_SIZE * 0.5, MM_DRAW_SIZE * 0.5), clamp(nz * MM_DRAW_SIZE, -MM_DRAW_SIZE * 0.5, MM_DRAW_SIZE * 0.5)


def is_pos_explored(wx, wz):
    gs = state.grid_size
    if len(state.explored) != gs:
        return False
    gx, gz = world_to_grid(wx, wz)
    if 0 <= gx < gs and 0 <= gz < gs:
        return state.explored[gx][gz]
    return False


def reveal_fog_around_player(force=False):
    global _last_fog_key
    gs = state.grid_size
    if gs <= 0 or len(state.explored) != gs or 'player' not in globals():
        return False
    px, pz = world_to_grid(player.x, player.z)
    door_sig = tuple(d.is_open for d in state.doors)
    cur_key = (state.floor, px, pz, door_sig)
    if not force and cur_key == _last_fog_key:
        return False
    _last_fog_key = cur_key

    closed_doors = {(d.grid_x, d.grid_z) for d in state.doors if not d.is_open}
    rad = 6 if state.is_boss_floor else 5
    max_sq = rad * rad + 6
    changed = False

    if 0 <= px < gs and 0 <= pz < gs and not state.explored[px][pz]:
        state.explored[px][pz] = True
        changed = True

    for gx in range(max(0, px - rad), min(gs, px + rad + 1)):
        for gz in range(max(0, pz - rad), min(gs, pz + rad + 1)):
            if (gx - px) ** 2 + (gz - pz) ** 2 > max_sq:
                continue
            steps = max(abs(gx - px), abs(gz - pz))
            if steps == 0:
                continue
            for s in range(1, steps + 1):
                ix = int(round(px + (gx - px) * s / steps))
                iz = int(round(pz + (gz - pz) * s / steps))
                if not (0 <= ix < gs and 0 <= iz < gs):
                    break
                if state.grid[ix][iz] == 1:
                    break
                if not state.explored[ix][iz]:
                    state.explored[ix][iz] = True
                    changed = True
                if (ix, iz) in closed_doors:
                    break
    return changed


def rebuild_minimap_static():
    global minimap_floor_mesh_ent, minimap_hazard_ent
    if minimap_floor_mesh_ent is not None:
        kill_entity_safe(minimap_floor_mesh_ent)
        minimap_floor_mesh_ent = None
    if minimap_hazard_ent is not None:
        kill_entity_safe(minimap_hazard_ent)
        minimap_hazard_ent = None

    gs = max(1, state.grid_size)
    has_fog = (len(state.explored) == gs)
    verts, tris = [], []
    for x0, z0, w, d in greedy_merge_rectangles(gs, lambda x, z: state.grid[x][z] == 0 and (not has_fog or state.explored[x][z])):
        x_left = (x0 / gs - 0.5) * MM_DRAW_SIZE
        x_right = ((x0 + w) / gs - 0.5) * MM_DRAW_SIZE
        z_bot = (z0 / gs - 0.5) * MM_DRAW_SIZE
        z_top = ((z0 + d) / gs - 0.5) * MM_DRAW_SIZE
        b = len(verts)
        verts.extend([Vec3(x_left, z_bot, 0), Vec3(x_right, z_bot, 0), Vec3(x_right, z_top, 0), Vec3(x_left, z_top, 0)])
        tris.extend([(b, b + 1, b + 2), (b, b + 2, b + 3)])
    if verts:
        minimap_floor_mesh_ent = Entity(parent=minimap_root, model=Mesh(vertices=verts, triangles=tris, mode='triangle'), color=color.rgb32(62, 74, 102), z=0.02)

    if state.hazards:
        hv, ht = [], []
        for x in range(gs):
            for z in range(gs):
                if state.grid[x][z] != 0 or (has_fog and not state.explored[x][z]):
                    continue
                wx, wz = x * CELL_SIZE, z * CELL_SIZE
                if any(abs(wx - hx) < hw + 0.6 and abs(wz - hz) < hd + 0.6 for hx, hz, _, hw, hd in state.hazards):
                    x0 = (x / gs - 0.5) * MM_DRAW_SIZE
                    x1 = ((x + 1) / gs - 0.5) * MM_DRAW_SIZE
                    z0 = (z / gs - 0.5) * MM_DRAW_SIZE
                    z1 = ((z + 1) / gs - 0.5) * MM_DRAW_SIZE
                    b = len(hv)
                    hv.extend([Vec3(x0, z0, 0), Vec3(x1, z0, 0), Vec3(x1, z1, 0), Vec3(x0, z1, 0)])
                    ht.extend([(b, b + 1, b + 2), (b, b + 2, b + 3)])
        if hv:
            minimap_hazard_ent = Entity(parent=minimap_root, model=Mesh(vertices=hv, triangles=ht, mode='triangle'), color=color.rgb32(190, 95, 25), z=0.015)


def update_minimap():
    if reveal_fog_around_player():
        rebuild_minimap_static()

    show_mm = state.minimap_enabled and not (state.paused or state.settings_open or state.game_over or scope_overlay.enabled)
    minimap_root.enabled = show_mm
    if not show_mm:
        return

    px, py = world_to_minimap(player.x, player.z)
    minimap_player_dot.position = Vec2(px, py)
    fwd = Vec3(player.forward.x, 0, player.forward.z)
    if fwd.length() > 0.001:
        fn = fwd.normalized()
        minimap_player_dir.position = Vec2(px + fn.x * 0.010, py + fn.z * 0.010)
    else:
        minimap_player_dir.position = Vec2(px, py + 0.010)

    idx = 0

    def push_marker(wx, wz, col, scl, rot=0):
        nonlocal idx
        if idx >= MM_MARKER_POOL_SIZE:
            return
        mx, my = world_to_minimap(wx, wz)
        m = minimap_markers[idx]
        m.enabled = True
        m.position = Vec2(mx, my)
        m.color = col
        m.scale = scl
        m.rotation_z = rot
        idx += 1

    for d in state.doors:
        if not is_pos_explored(d.x, d.z):
            continue
        col = color.red if d.locked else (color.rgb32(60, 140, 150) if d.is_open else color.orange)
        scl = (0.0035, 0.009) if d.along_x else (0.009, 0.0035)
        push_marker(d.x, d.z, col, scl)
    if state.shop_shrine and is_pos_explored(state.shop_shrine.x, state.shop_shrine.z):
        push_marker(state.shop_shrine.x, state.shop_shrine.z, color.azure, 0.010, rot=45)
    if state.portal and is_pos_explored(state.portal.x, state.portal.z):
        push_marker(state.portal.x, state.portal.z, color.lime if state.portal.unlocked else color.rgb32(170, 45, 70), 0.012, rot=45)
    for c in state.chests:
        if not c.opened and is_pos_explored(c.x, c.z):
            push_marker(c.x, c.z, color.gold, 0.009)
    for item in state.loot_items:
        if item.alive and item.kind == 'potion' and is_pos_explored(item.x, item.z):
            push_marker(item.x, item.z, color.lime, 0.006)
    for idol in state.seraph_idols:
        if idol.alive and is_pos_explored(idol.x, idol.z):
            push_marker(idol.x, idol.z, color.cyan, 0.008)
    if state.weakness_lamp and state.weakness_lamp.alive and is_pos_explored(state.weakness_lamp.x, state.weakness_lamp.z):
        push_marker(state.weakness_lamp.x, state.weakness_lamp.z, state.weakness_lamp.current_color(), 0.011)
    for e in state.enemies:
        if not e.alive or not is_pos_explored(e.x, e.z):
            continue
        if e.kind == 'megaboss':
            if not state.is_boss_floor or state.boss_activated:
                push_marker(e.x, e.z, color.magenta if e.enraged else color.rgb32(255, 50, 90), 0.016, rot=45)
        else:
            push_marker(e.x, e.z, color.red, 0.0065)

    for k in range(idx, MM_MARKER_POOL_SIZE):
        if minimap_markers[k].enabled:
            minimap_markers[k].enabled = False


Entity(parent=camera.ui, model='quad', scale=(0.41, 0.185), position=window.top_left + Vec2(0.22, -0.108), color=Color(0, 0, 0, 0.48), z=0.1)
hud_stats = Text(text='', position=window.top_left + Vec2(0.03, -0.03), origin=(-0.5, 0.5), scale=1.10, color=color.white)
hud_slots = Text(text='', position=window.bottom_left + Vec2(0.03, 0.08), origin=(-0.5, -0.5), scale=1.0, color=color.cyan)
hud_ammo = Text(text='', position=window.bottom_right + Vec2(-0.04, 0.08), origin=(0.5, -0.5), scale=1.30, color=color.gold)
status_prompt = Text(text='', position=(0, -0.10), origin=(0, 0), scale=1.25, color=color.yellow, z=-0.05)

HP_BAR_W, HP_BAR_Y = 0.52, -0.365
Entity(parent=camera.ui, model='quad', scale=(HP_BAR_W + 0.014, 0.044), position=(0, HP_BAR_Y), color=color.dark_gray, z=0.05)
Entity(parent=camera.ui, model='quad', scale=(HP_BAR_W, 0.034), position=(0, HP_BAR_Y), color=color.rgb32(25, 18, 22), z=0.02)
hp_bar_trail = Entity(parent=camera.ui, model='quad', origin=(-0.5, 0), position=(-HP_BAR_W * 0.5, HP_BAR_Y), scale=(HP_BAR_W, 0.034), color=color.white, z=0.01)
hp_bar_fill = Entity(parent=camera.ui, model='quad', origin=(-0.5, 0), position=(-HP_BAR_W * 0.5, HP_BAR_Y), scale=(HP_BAR_W, 0.034), color=color.rgb32(215, 45, 55), z=-0.01)
hp_bar_text = Text(text='生命值: 100 / 100', position=(0, HP_BAR_Y), origin=(0, 0), scale=1.05, color=color.white, z=-0.03)

Entity(parent=camera.ui, model='quad', scale=(HP_BAR_W * 0.49, 0.010), position=(-HP_BAR_W * 0.255, HP_BAR_Y - 0.028), color=color.rgb32(20, 28, 36), z=0.02)
dash_bar_fill = Entity(parent=camera.ui, model='quad', origin=(-0.5, 0), position=(-HP_BAR_W * 0.5, HP_BAR_Y - 0.028), scale=(HP_BAR_W * 0.49, 0.010), color=color.cyan, z=-0.01)
shield_bar_bg = Entity(parent=camera.ui, model='quad', scale=(HP_BAR_W * 0.49, 0.010), position=(HP_BAR_W * 0.255, HP_BAR_Y - 0.028), color=color.rgb32(20, 28, 36), z=0.02)
shield_bar_fill = Entity(parent=camera.ui, model='quad', origin=(-0.5, 0), position=(HP_BAR_W * 0.01, HP_BAR_Y - 0.028), scale=(HP_BAR_W * 0.49, 0.010), color=color.gold, z=-0.01)

hud_controls = Text(text='WASD:移动 | 空格:跳跃 | Shift:冲刺 | 左键:攻击 | 右键:开镜/举盾 | R:消耗弹匣换弹 | F:血瓶 | 1~4/Q:切武器 | E:交互 | M:小地图 | B:商店', position=(0, -0.455), origin=(0, 0), scale=0.68, color=color.light_gray)
interact_prompt = Text(text='', position=(0, -0.17), origin=(0, 0), scale=1.4, color=color.gold)
banner_text = Text(text='', position=(0, 0.18), origin=(0, 0), scale=1.55, color=color.white)
banner_timer = 0.0
_last_stats_str = _last_slots_str = _last_ammo_str = _last_hp_str = _last_status_str = _last_interact_str = ''


def show_banner(msg, col=color.white, duration=2.5):
    global banner_timer
    banner_text.text, banner_text.color, banner_timer = msg, col, duration


def slot_display_name(s):
    return '大剑' if s == 'sword' else ('圣盾' if s == 'shield' else GUN_CONFIGS[s]['name'])


def update_hud():
    global _last_stats_str, _last_slots_str, _last_ammo_str, _last_hp_str
    alive_enemies = sum(1 for e in state.enemies if e.alive)
    new_stats = f'当前层数: 第 {state.floor} 层\n持有金币: {player.gold}\n背包: 血瓶x{player.potions}[F] | 弹匣x{player.magazines}\n剩余敌人: {alive_enemies}'
    if new_stats != _last_stats_str:
        hud_stats.text = _last_stats_str = new_stats

    parts = [f'>[{i+1}] {slot_display_name(player.weapons[i])}<' if i == player.active_idx else f'[{i+1}] {slot_display_name(player.weapons[i])}' if i < len(player.weapons) else f'[{i+1}] 空槽' for i in range(MAX_WEAPON_SLOTS)]
    new_slots = '  '.join(parts)
    if new_slots != _last_slots_str:
        hud_slots.text = _last_slots_str = new_slots

    if player.active_slot == 'sword':
        ammo_str, hud_ammo.color = f'近战伤害: {player.melee_dmg}', color.cyan
    elif player.active_slot == 'shield':
        ammo_str = '圣盾就绪' if player.shield_cd_timer <= 0 else f'圣盾冷却: {player.shield_cd_timer:.1f}秒'
        hud_ammo.color = color.gold if player.shield_cd_timer <= 0 else color.orange
    else:
        cur_a, max_a = player.ammo.get(player.active_slot, 0), player.get_max_mag(player.active_slot)
        ammo_str = f'弹药: {cur_a} / {max_a}  (弹匣: {player.magazines})'
        hud_ammo.color = color.red if (cur_a == 0 and player.magazines == 0) else (color.orange if cur_a <= max(1, max_a // 4) else color.gold)
    if ammo_str != _last_ammo_str:
        hud_ammo.text = _last_ammo_str = ammo_str

    has_shield = ('shield' in player.weapons)
    shield_bar_bg.enabled = shield_bar_fill.enabled = has_shield

    hp_bar_fill.scale_x = max(0.0001, HP_BAR_W * clamp(player.hp / max(1, player.max_hp), 0.0, 1.0))
    hp_str = f'生命值: {player.hp} / {player.max_hp}'
    if hp_str != _last_hp_str:
        hp_bar_text.text = _last_hp_str = hp_str


# ================= 商店系统 =================
shop_panel = Entity(parent=camera.ui, enabled=False, z=-0.5)
Entity(parent=shop_panel, model='quad', scale=(1.28, 0.90), color=Color(0.07, 0.08, 0.13, 0.95))
Text(parent=shop_panel, text='地牢军火库 & 强化商店（上限4把装备）', position=(0, 0.39), origin=(0, 0), scale=1.55, color=color.gold)
shop_gold_text = Text(parent=shop_panel, text='', position=(0, 0.32), origin=(0, 0), scale=1.02, color=color.yellow)
Text(parent=shop_panel, text='-- 属性强化与背包补给 --', position=(-0.29, 0.245), origin=(0, 0), scale=1.08, color=color.cyan)
Text(parent=shop_panel, text='-- 装备与枪械库（爆头2倍伤害）--', position=(0.29, 0.245), origin=(0, 0), scale=1.05, color=color.orange)

gun_shop_buttons = {}
upgrade_shop_buttons = {}
replace_target_idx = 3
replace_toggle_btn = Button(parent=shop_panel, text='满4把时替换: 第4格', scale=(0.54, 0.060), position=(0.29, -0.24), color=color.rgb32(65, 70, 95))


def get_upgrade_cost(ukey):
    cfg = UPGRADE_CONFIGS[ukey]
    return cfg['base'] + player.upgrade_counts[ukey] * cfg['step']


def cycle_replace_slot():
    global replace_target_idx
    replace_target_idx = 1 if replace_target_idx >= 3 else replace_target_idx + 1
    refresh_shop_buttons()


replace_toggle_btn.on_click = cycle_replace_slot


def refresh_shop_buttons():
    shop_gold_text.text = f'金币: {player.gold}  |  背包: 血瓶x{player.potions} · 弹匣x{player.magazines}  |  装备 ({len(player.weapons)}/4): ' + ' | '.join(f'{i+1}:{slot_display_name(w)}' for i, w in enumerate(player.weapons))
    t_name = slot_display_name(player.weapons[replace_target_idx]) if replace_target_idx < len(player.weapons) else '空槽'
    replace_toggle_btn.text = f'满4把时替换: 第 {replace_target_idx + 1} 格 ({t_name})'
    up_meta = [
        (1, None, f'急救血瓶：存入背包 (+15%上限) ({POTION_PRICE} 金币)'),
        (7, None, f'战术弹匣：存入背包 (+1个弹匣) ({MAGAZINE_PRICE} 金币)'),
        (2, 'melee', '磨砺大剑：近战伤害 +12'),
        (3, 'speed', '疾风战靴：移速+ 冲刺CD-'),
        (4, 'hp', '生命之心：上限 +20 并回满'),
        (5, 'gun_dmg', '空尖弹头：全枪械伤害 +14%'),
        (6, 'mag', '扩容弹匣：容量 +25% 换弹+12% +1弹匣'),
    ]
    for iid, ukey, base_txt in up_meta:
        btn = upgrade_shop_buttons.get(iid)
        if btn is None:
            continue
        if ukey is None:
            btn.text = base_txt
        else:
            lv = player.upgrade_counts[ukey]
            if ukey == 'speed' and player.base_speed >= MAX_PLAYER_SPEED and player.dash_cd <= MIN_DASH_CD:
                btn.text = f'[已达上限 Lv.{lv}] {base_txt.split("：")[0]}'
                btn.color = color.rgb32(42, 72, 58)
            else:
                btn.text = f'[Lv.{lv}] {base_txt} ({get_upgrade_cost(ukey)} 金币)'
                btn.color = color.rgb32(45, 55, 80)

    labels = {
        'shield': ('圣盾 - 右键格挡/左键盾击', 60),
        'deagle': ('沙漠之鹰 - 64伤害 (7发)', 70),
        'minigun': ('火神加特林 - 极速 (65发)', 125),
        'sniper': ('电磁狙击枪 - 145穿透 (4发)', 115),
    }
    for gid, btn in gun_shop_buttons.items():
        title, cost = labels[gid]
        if gid in player.weapons:
            btn.text, btn.color = f'[已拥有] 点击装备 {title.split(" -")[0]}', color.rgb32(45, 95, 65)
        else:
            btn.text, btn.color = f'{title} ({cost} 金币)', color.rgb32(60, 50, 75)


def buy_upgrade(item_id):
    if item_id == 1:
        if player.gold < POTION_PRICE:
            return show_banner('金币不足！', color.red)
        player.gold -= POTION_PRICE
        player.potions += 1
        show_banner(f'购买急救血瓶存入背包！（当前: {player.potions} 瓶，按 [F] 回复15%上限）', color.lime)
    elif item_id == 7:
        if player.gold < MAGAZINE_PRICE:
            return show_banner('金币不足！', color.red)
        player.gold -= MAGAZINE_PRICE
        player.magazines += 1
        show_banner(f'购买战术弹匣存入背包！（当前背包弹匣: {player.magazines} 个，按 [R] 换弹）', color.gold)
    elif item_id == 2:
        cost = get_upgrade_cost('melee')
        if player.gold < cost:
            return show_banner(f'金币不足（需 {cost} 金币）！', color.red)
        player.gold -= cost
        player.upgrade_counts['melee'] += 1
        player.melee_dmg += 12
        show_banner(f'大剑强化 Lv.{player.upgrade_counts["melee"]}！近战伤害 -> {player.melee_dmg}', color.cyan)
    elif item_id == 3:
        if player.base_speed >= MAX_PLAYER_SPEED and player.dash_cd <= MIN_DASH_CD:
            return show_banner('移速与冲刺冷却已达物理上限！', color.yellow)
        cost = get_upgrade_cost('speed')
        if player.gold < cost:
            return show_banner(f'金币不足（需 {cost} 金币）！', color.red)
        player.gold -= cost
        player.upgrade_counts['speed'] += 1
        player.base_speed = min(MAX_PLAYER_SPEED, round(player.base_speed + 0.55, 2))
        player.dash_cd = max(MIN_DASH_CD, round(player.dash_cd - 0.10, 2))
        show_banner(f'移速: {player.base_speed}/{MAX_PLAYER_SPEED} | 冲刺CD: {player.dash_cd}秒', color.azure)
    elif item_id == 4:
        cost = get_upgrade_cost('hp')
        if player.gold < cost:
            return show_banner(f'金币不足（需 {cost} 金币）！', color.red)
        player.gold -= cost
        player.upgrade_counts['hp'] += 1
        player.max_hp += 20
        player.hp = player.max_hp
        show_banner(f'生命上限 +20（Lv.{player.upgrade_counts["hp"]}）并回满生命！', color.lime)
    elif item_id == 5:
        cost = get_upgrade_cost('gun_dmg')
        if player.gold < cost:
            return show_banner(f'金币不足（需 {cost} 金币）！', color.red)
        player.gold -= cost
        player.upgrade_counts['gun_dmg'] += 1
        player.gun_dmg_mult = round(player.gun_dmg_mult + 0.14, 2)
        show_banner(f'空尖弹头 Lv.{player.upgrade_counts["gun_dmg"]}！全枪械伤害倍率 -> {int(round(player.gun_dmg_mult * 100))}%！', color.orange)
    elif item_id == 6:
        cost = get_upgrade_cost('mag')
        if player.gold < cost:
            return show_banner(f'金币不足（需 {cost} 金币）！', color.red)
        player.gold -= cost
        player.upgrade_counts['mag'] += 1
        player.mag_mult = round(player.mag_mult + 0.25, 2)
        player.reload_mult = max(0.35, round(player.reload_mult * 0.88, 3))
        player.magazines += 1
        show_banner(f'扩容弹匣 Lv.{player.upgrade_counts["mag"]}！容量 +25%、换弹加速并附赠 1 个备用弹匣！', color.yellow)
    refresh_shop_buttons()
    update_hud()


def buy_or_equip_gun(gid, cost):
    name = slot_display_name(gid)
    if gid in player.weapons:
        player.equip_index(player.weapons.index(gid))
        show_banner(f'已装备 {name}！', color.cyan)
        return
    if player.gold < cost:
        show_banner('金币不足！', color.red)
        return
    player.gold -= cost
    if len(player.weapons) < MAX_WEAPON_SLOTS:
        player.weapons.append(gid)
        new_idx = len(player.weapons) - 1
    else:
        new_idx = clamp(replace_target_idx, 1, MAX_WEAPON_SLOTS - 1)
        player.weapons[new_idx] = gid
    if gid in GUN_CONFIGS:
        player.ammo[gid] = player.get_max_mag(gid)
    player.equip_index(new_idx)
    show_banner(f'已购买并装备 {name}（第 {new_idx + 1} 格）！', color.gold)
    refresh_shop_buttons()
    update_hud()


for label, iid, yp in [
    (f'急救血瓶：存入背包 (+15%上限) ({POTION_PRICE} 金币)', 1, 0.165),
    (f'战术弹匣：存入背包 (+1个弹匣) ({MAGAZINE_PRICE} 金币)', 7, 0.085),
    ('磨砺大剑：近战伤害 +12', 2, 0.005),
    ('疾风战靴：移速+ 冲刺CD-', 3, -0.075),
    ('生命之心：上限 +20 并回满', 4, -0.155),
    ('空尖弹头：全枪械伤害 +14%', 5, -0.235),
    ('扩容弹匣：容量 +25% 换弹+12% +1弹匣', 6, -0.315),
]:
    upgrade_shop_buttons[iid] = Button(parent=shop_panel, text=label, scale=(0.54, 0.062), position=(-0.29, yp), color=color.rgb32(45, 55, 80), highlight_color=color.rgb32(75, 90, 130), on_click=Func(buy_upgrade, iid))

for gid, cost, yp in [('shield', 60, 0.15), ('deagle', 70, 0.055), ('minigun', 125, -0.04), ('sniper', 115, -0.135)]:
    gun_shop_buttons[gid] = Button(parent=shop_panel, text='', scale=(0.54, 0.076), position=(0.29, yp), color=color.rgb32(60, 50, 75), highlight_color=color.rgb32(95, 75, 115), on_click=Func(buy_or_equip_gun, gid, cost))

close_shop_btn = Button(parent=shop_panel, text='关闭商店 [B / ESC]', scale=(0.36, 0.068), position=(0.29, -0.33), color=color.rgb32(140, 45, 45))


def toggle_shop(force_close=False):
    if state.game_over or state.settings_open:
        return
    if force_close or state.paused:
        state.paused, shop_panel.enabled, mouse.locked = False, False, True
    else:
        if state.is_boss_floor and state.boss_activated and state.boss and state.boss.alive:
            show_banner('BOSS 战已锁死大门，无法返回商店购买补给！', color.red, 1.8)
            return
        state.paused = True
        player.cancel_search()
        player.is_ads = player.shield_raised = scope_overlay.enabled = False
        refresh_shop_buttons()
        shop_panel.enabled, mouse.locked = True, False


close_shop_btn.on_click = Func(toggle_shop, True)


# ================= 设置 & 结束画面 =================
settings_panel = Entity(parent=camera.ui, enabled=False, z=-0.55)
Entity(parent=settings_panel, model='quad', scale=(0.80, 0.66), color=Color(0.08, 0.09, 0.14, 0.95))
Text(parent=settings_panel, text='暂停与设置', position=(0, 0.25), origin=(0, 0), scale=1.8, color=color.cyan)
sens_label = Text(parent=settings_panel, text='鼠标灵敏度: 40', position=(0, 0.15), origin=(0, 0), scale=1.3, color=color.white)
sens_slider = Slider(min=5, max=120, default=40, step=1, dynamic=True, parent=settings_panel, position=Vec2(-0.25, 0.06), z=-0.02)


def apply_sensitivity(val):
    player.set_sensitivity(val)
    sens_label.text = f'鼠标灵敏度: {player.mouse_sens_val}'
    if int(round(sens_slider.value)) != player.mouse_sens_val:
        sens_slider.value = player.mouse_sens_val
    update_hud()


sens_slider.on_value_changed = lambda: apply_sensitivity(sens_slider.value)
for txt, delta, xp in [('-10', -10, -0.21), ('-2', -2, -0.07), ('+2', 2, 0.07), ('+10', 10, 0.21)]:
    Button(parent=settings_panel, text=txt, scale=(0.11, 0.06), position=(xp, -0.03), color=color.rgb32(55, 65, 95), highlight_color=color.rgb32(85, 100, 145), on_click=Func(lambda d=delta: apply_sensitivity(player.mouse_sens_val + d)))


def toggle_settings(force_close=False):
    if state.game_over or state.paused:
        return
    if force_close or state.settings_open:
        state.settings_open, settings_panel.enabled, mouse.locked = False, False, True
    else:
        state.settings_open = True
        player.cancel_search()
        player.is_ads = player.shield_raised = scope_overlay.enabled = False
        sens_label.text = f'鼠标灵敏度: {player.mouse_sens_val}'
        sens_slider.value = player.mouse_sens_val
        settings_panel.enabled, mouse.locked = True, False


Button(parent=settings_panel, text='继续游戏 [ESC]', scale=(0.30, 0.075), position=(-0.18, -0.15), color=color.rgb32(45, 125, 80), on_click=Func(toggle_settings, True))
restart_from_menu_btn = Button(parent=settings_panel, text='重新开始 (第1层)', scale=(0.30, 0.075), position=(0.18, -0.15), color=color.rgb32(150, 95, 35))
Button(parent=settings_panel, text='退出游戏', scale=(0.34, 0.075), position=(0, -0.25), color=color.rgb32(160, 40, 45), on_click=application.quit)

gameover_panel = Entity(parent=camera.ui, enabled=False, z=-0.6)
Entity(parent=gameover_panel, model='quad', scale=(0.82, 0.50), color=Color(0.15, 0.02, 0.02, 0.94))
gameover_text = Text(parent=gameover_panel, text='你已阵亡', position=(0, 0.12), origin=(0, 0), scale=2.2, color=color.red)
restart_btn = Button(parent=gameover_panel, text='重新挑战', scale=(0.32, 0.085), position=(-0.18, -0.09), color=color.azure)
Button(parent=gameover_panel, text='退出游戏', scale=(0.32, 0.085), position=(0.18, -0.09), color=color.rgb32(160, 40, 45), on_click=application.quit)


def trigger_game_over():
    state.game_over = True
    player.cancel_search()
    player.is_ads = player.shield_raised = scope_overlay.enabled = blind_overlay.enabled = False
    gameover_text.text = f'你倒在了第 {state.floor} 层'
    gameover_panel.enabled, mouse.locked = True, False


def restart_game():
    state.game_over = state.paused = state.settings_open = False
    state.hitstop_timer = 0.0
    state.bosses_killed = 0
    state.boss_activated = False
    state.boss_gate_door = None
    gameover_panel.enabled = shop_panel.enabled = settings_panel.enabled = scope_overlay.enabled = blind_overlay.enabled = False
    player.cancel_search()
    player.max_hp, player.hp, player.gold, player.potions, player.magazines = 100, 100, 45, 0, 4
    player.melee_dmg, player.gun_dmg_mult, player.base_speed, player.dash_cd = 42, 1.0, 6.8, 1.10
    player.shield_cd = 0.8
    player.shield_cd_timer = player.snare_timer = player.blind_timer = player.spread_bloom = 0.0
    player.vy = 0.0
    player.grounded = True
    player.coyote_timer = 0.12
    player.jump_buffer = 0.0
    player.hazard_tick = 0.0
    player.hazard_stacks = 0
    player.hazard_out_timer = 0.0
    player.mag_mult, player.reload_mult = 1.0, 1.0
    player.upgrade_counts = {'melee': 0, 'speed': 0, 'hp': 0, 'gun_dmg': 0, 'mag': 0}
    player.weapons = ['sword', 'pistol']
    player.ammo = {'pistol': player.get_max_mag('pistol')}
    player.equip_index(0)
    mouse.locked = True
    build_floor(1)


restart_btn.on_click = restart_from_menu_btn.on_click = restart_game


# ================= 8. 攻击、交互与主循环 =================
def perform_attack():
    if player.attack_timer > 0 or state.hitstop_timer > 0 or player.reload_timer > 0:
        return
    if player.active_slot == 'sword':
        player.attack_timer, player.swing_timer = 0.34, player.swing_duration
        player.combo_side *= -1
        cam_fwd = camera.forward.normalized()
        fwd_flat = Vec3(camera.forward.x, 0, camera.forward.z)
        fwd_flat = fwd_flat.normalized() if fwd_flat.length() > 0.001 else Vec3(0, 0, 1)
        eye_pos = player.position + Vec3(0, 1.4, 0)
        hit_any = False

        for e in list(state.enemies):
            if not e.alive:
                continue
            target_c = e.position + Vec3(0, e.hit_height, 0)
            to_3d = target_c - eye_pos
            dist_3d = to_3d.length()
            dist_flat = math.hypot(to_3d.x, to_3d.z)
            if 0.01 < dist_flat <= 6.4 and dist_3d <= 7.8 and abs(to_3d.y) <= 6.5 and cam_fwd.dot(to_3d.normalized()) > 0.14:
                if not raycast(eye_pos, to_3d.normalized(), distance=max(0.1, dist_3d - 0.5), traverse_target=level_root).hit:
                    hit_pos = Vec3(e.position) + Vec3(0, e.hit_height, 0)
                    dmg = int(player.melee_dmg * 1.3) if (getattr(e, 'has_riot_shield', False) or getattr(e, 'is_armored', False)) else player.melee_dmg
                    e.take_damage(dmg, knockback_dir=fwd_flat)
                    spawn_sparks(hit_pos, color.cyan, 4)
                    hit_any = True
        if hit_any:
            state.hitstop_timer = 0.045
            player.add_shake(0.14, 0.042)
            camera.fov = max(camera.fov, 93.5)
            trigger_hitmarker(is_headshot=False)
    elif player.active_slot == 'shield':
        player.attack_timer, player.shield_bash_timer = 0.55, 0.22
        fwd = Vec3(camera.forward.x, 0, camera.forward.z).normalized()
        for e in list(state.enemies):
            if not e.alive:
                continue
            te = Vec3(e.position.x - player.x, 0, e.position.z - player.z)
            if 0.01 < te.length() <= 3.8 and fwd.dot(te.normalized()) > 0.25:
                hit_pos = Vec3(e.position) + Vec3(0, 1.1, 0)
                e.take_damage(20, knockback_dir=fwd * 1.6)
                spawn_sparks(hit_pos, color.gold, 4)
                trigger_hitmarker(is_headshot=False)
    else:
        gid = player.active_slot
        cur_ammo = player.ammo.get(gid, 0)
        if cur_ammo <= 0:
            player.start_reload()
            return
        player.ammo[gid] = cur_ammo - 1
        update_hud()
        cfg = GUN_CONFIGS[gid]
        player.attack_timer = cfg['cd']
        player.gun_recoil = cfg['recoil'] * (0.65 if player.is_ads else 1.0)
        player.muzzle_timer = 0.045
        player.muzzle_flash.enabled = not (player.is_ads and gid == 'sniper')
        player.muzzle_flash.rotation_z = random.uniform(0, 360)
        player.muzzle_flash.color = cfg['col']
        if gid in ('deagle', 'sniper'):
            player.add_shake(0.10, 0.030 if gid == 'deagle' else 0.048)

        base_sp = cfg['ads_spread'] if player.is_ads else cfg['spread']
        moving = held_keys['w'] or held_keys['a'] or held_keys['s'] or held_keys['d']
        sp = base_sp + (0.015 if (moving and not player.is_ads) else 0.0) + player.spread_bloom * (0.45 if player.is_ads else 1.0)
        aim_dir = camera.forward + Vec3(random.uniform(-sp, sp), random.uniform(-sp, sp), random.uniform(-sp, sp))
        player.spread_bloom = min(0.085, player.spread_bloom + cfg['recoil'] * 0.16)

        spawn_pos = camera.world_position + camera.forward * 0.85 + (Vec3(0, -0.05, 0) if player.is_ads else camera.right * 0.20 - camera.up * 0.10)
        shot_dmg = max(1, int(round(cfg['dmg'] * player.gun_dmg_mult)))
        Projectile(spawn_pos, aim_dir, damage=shot_dmg, speed=cfg['speed'], col=cfg['col'], is_enemy=False, pierce=cfg['pierce'], scale_val=0.30 if gid == 'sniper' else 0.20)
        if player.ammo[gid] <= 0:
            if player.magazines > 0:
                player.start_reload()
            else:
                show_banner('当前弹匣打空且背包无备用弹匣！请在商店购买弹匣！', color.red, 1.8)


def input(key):
    try:
        if state.game_over:
            return
        if key == 'b':
            toggle_shop()
            return
        if key == 'escape':
            toggle_shop(force_close=True) if state.paused else toggle_settings()
            return
        if state.paused or state.settings_open:
            return

        if key == 'm':
            state.minimap_enabled = not state.minimap_enabled
            show_banner('小地图已开启' if state.minimap_enabled else '小地图已隐藏', color.cyan, 1.0)
        elif key in ('1', '2', '3', '4'):
            player.equip_index(int(key) - 1)
        elif key == 'q':
            player.cycle_weapon(1)
        elif key == 'scroll up':
            player.cycle_weapon(-1)
        elif key == 'scroll down':
            player.cycle_weapon(1)
        elif key == 'r':
            player.start_reload()
        elif key in ('f', 'h'):
            player.use_potion()
        elif key == 'space':
            player.request_jump()
        elif key == 'left shift':
            player.trigger_dash()
        elif key == 'left mouse down':
            perform_attack()
        elif key == 'e':
            closest_loot, closest_d = None, 3.6
            for item in state.loot_items:
                if item.alive and distance(player.position, item.position) < closest_d:
                    closest_d = distance(player.position, item.position)
                    closest_loot = item
            if closest_loot is not None:
                closest_loot.pickup()
                return
            for c in state.chests:
                if not c.opened and distance(player.position, c.position) < 4.0:
                    c.start_search()
                    return
            for d in state.doors:
                if distance(player.position, d.position) < 5.5:
                    d.toggle()
                    return
            if state.shop_shrine and distance(player.position, state.shop_shrine.position) < 4.5:
                toggle_shop()
                return
            if state.portal and distance(player.position, state.portal.position) < 4.2:
                if state.portal.unlocked:
                    player.hp = min(player.max_hp, player.hp + max(25, int(round(player.max_hp * 0.25))))
                    build_floor(state.floor + 1)
                else:
                    show_banner('撤离点未解锁（需先击败本层 BOSS）！', color.red)
    except Exception:
        log_runtime_error()


def update():
    global banner_timer, hitmarker_timer, headshot_timer, _last_status_str, _last_interact_str
    try:
        dt = min(time.dt, 0.05)
        for fl, spd in ((damage_flash, 1.6), (block_flash, 1.8), (heal_flash, 1.6)):
            if fl.enabled:
                fl.alpha = max(0.0, fl.alpha - dt * spd)
                if fl.alpha <= 0.01:
                    fl.enabled = False
        if blind_overlay.enabled:
            if player.blind_timer > 0:
                blind_overlay.alpha = clamp(player.blind_timer / 2.6, 0.0, 0.92)
            else:
                blind_overlay.enabled = False
        if hitmarker_timer > 0:
            hitmarker_timer -= dt
            if hitmarker_timer <= 0:
                hitmarker_group.enabled = False
        if headshot_timer > 0:
            headshot_timer -= dt
            if headshot_timer <= 0:
                headshot_prompt.enabled = False

        tw = hp_bar_fill.scale_x
        hp_bar_trail.scale_x = max(tw, lerp(hp_bar_trail.scale_x, tw, dt * 5.0)) if hp_bar_trail.scale_x > tw else tw
        if banner_timer > 0:
            banner_timer -= dt
            if banner_timer <= 0:
                banner_text.text = ''

        update_minimap()

        if state.paused or state.settings_open or state.game_over:
            return

        if player.snare_timer > 0:
            new_st, st_col = f'被禁锢! {player.snare_timer:.1f}秒', color.magenta
        elif player.blind_timer > 0:
            new_st, st_col = f'被致盲! {player.blind_timer:.1f}秒', color.white
        elif player.reload_timer > 0:
            new_st, st_col = f'换弹中... {player.reload_timer:.1f}秒', color.yellow
        else:
            new_st, st_col = '', color.yellow
        if new_st != _last_status_str:
            status_prompt.text, status_prompt.color, _last_status_str = new_st, st_col, new_st

        dr = 1.0 - clamp(player.dash_cd_timer / max(0.01, player.dash_cd), 0.0, 1.0)
        dash_bar_fill.scale_x = max(0.0001, HP_BAR_W * 0.49 * dr)
        dash_bar_fill.color = color.cyan if dr >= 0.99 else color.azure
        sr = 1.0 - clamp(player.shield_cd_timer / max(0.01, player.shield_cd), 0.0, 1.0)
        shield_bar_fill.scale_x = max(0.0001, HP_BAR_W * 0.49 * sr)
        shield_bar_fill.color = color.gold if sr >= 0.99 else color.orange

        if state.hitstop_timer > 0:
            state.hitstop_timer = max(0.0, state.hitstop_timer - dt)
            return
        if mouse.left:
            perform_attack()

        if state.is_boss_floor and not state.boss_activated and player.z >= state.boss_trigger_z:
            state.boss_activated = True
            if state.boss_gate_door is not None:
                state.boss_gate_door.lock_shut()
            if state.boss and state.boss.alive:
                if state.boss.tier >= 2 and state.boss.variant != 'dreadlord':
                    state.boss._spawn_minions(['riot_shield', 'armored', 'healer'], min(3, state.boss.tier - 1))
                boss_ui_group.enabled = True
                update_boss_bar()
                show_banner(f'BOSS 现身：{state.boss.title}（{state.boss.max_hp} HP）！商店大门已自动锁死！', color.red, 3.6)
            if reveal_fog_around_player(force=True):
                rebuild_minimap_static()

        for lr in (state.projectiles, state.enemy_projectiles, state.shockwaves, state.orbital_strikes, state.dynamic_zones, state.loot_items, state.coins, state.seraph_idols):
            for obj in list(lr):
                if not obj.step(dt):
                    if obj in lr:
                        lr.remove(obj)
                    kill_entity_safe(obj)
        if state.weakness_lamp is not None:
            state.weakness_lamp.step(dt)
        for e in list(state.enemies):
            if e.alive:
                e.step(dt)
        for sp in list(state.sparks):
            if not sp.update_spark(dt):
                if sp in state.sparks:
                    state.sparks.remove(sp)
                kill_entity_safe(sp)

        if state.portal:
            state.portal.core.rotation_y += (160 if state.portal.unlocked else 30) * dt
        if player.active_slot == 'shield' and player.shield_cd_timer > 0:
            na = f'圣盾冷却: {player.shield_cd_timer:.1f}秒'
            if na != hud_ammo.text:
                hud_ammo.text = na

        prompt = ''
        if player.searching_chest is not None:
            prompt = '正在搜索宝箱...（走远即中断）'
        else:
            cl, cd = None, 3.6
            for item in state.loot_items:
                if item.alive and distance(player.position, item.position) < cd:
                    cd = distance(player.position, item.position)
                    cl = item
            if cl is not None:
                prompt = f'[E] 拾取 金币袋 (+{cl.value})' if cl.kind == 'gold' else '[E] 拾取 急救血瓶 (存入背包，按 F 回血15%)'
            else:
                for c in state.chests:
                    if not c.opened and distance(player.position, c.position) < 4.0:
                        prompt = '[E] 搜索宝箱 (1.25秒)'
                        break
        if not prompt:
            for d in state.doors:
                if distance(player.position, d.position) < 5.5:
                    prompt = '大门已锁死（击败BOSS后解锁）' if d.locked else ('[E] 关门' if d.is_open else '[E] 开门')
                    break
        if not prompt and state.shop_shrine and distance(player.position, state.shop_shrine.position) < 4.5:
            prompt = '[E] 打开军火商店'
        elif not prompt and state.portal and distance(player.position, state.portal.position) < 4.2:
            prompt = '[E] 撤离并进入下一层' if state.portal.unlocked else '撤离点未解锁（需击败本层 BOSS）'
        if prompt != _last_interact_str:
            interact_prompt.text = _last_interact_str = prompt
    except Exception:
        log_runtime_error()


if __name__ == '__main__':
    player = DungeonPlayer()
    build_floor(1)
    app.run()
