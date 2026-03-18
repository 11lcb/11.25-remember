import pygame
import sys
import random
import math

# 初始化
pygame.init()
WIDTH, HEIGHT = 1024, 600
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("植物大战僵尸 - 简化版")
clock = pygame.time.Clock()

# 颜色
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
GREEN = (34, 139, 34)
DARK_GREEN = (0, 100, 0)
LIGHT_GREEN = (144, 238, 144)
BROWN = (139, 69, 19)
YELLOW = (255, 255, 0)
ORANGE = (255, 165, 0)
RED = (255, 0, 0)
GRAY = (128, 128, 128)
BLUE = (0, 0, 255)
PURPLE = (128, 0, 128)
SKIN = (255, 224, 189)
DARK_BLUE = (0, 0, 139)

# 游戏参数
ROWS = 5
COLS = 9
CELL_WIDTH = 80
CELL_HEIGHT = 80
GRID_OFFSET_X = 250
GRID_OFFSET_Y = 100
SUN_VALUE = 25

# 字体 - 检查系统可用字体
available_fonts = pygame.font.get_fonts()
if "pingfang" in available_fonts:
    font_name = "pingfang"
elif "stheiti" in available_fonts:
    font_name = "stheiti"
elif "heiti" in available_fonts:
    font_name = "heiti"
elif "simhei" in available_fonts:
    font_name = "simhei"
elif "microsoftyahei" in available_fonts:
    font_name = "microsoftyahei"
else:
    font_name = "arialunicode"

font_large = pygame.font.SysFont(font_name, 36)
font_medium = pygame.font.SysFont(font_name, 24)
font_small = pygame.font.SysFont(font_name, 18)

class Plant:
    def __init__(self, row, col, plant_type):
        self.row = row
        self.col = col
        self.type = plant_type
        self.x = GRID_OFFSET_X + col * CELL_WIDTH + CELL_WIDTH // 2
        self.y = GRID_OFFSET_Y + row * CELL_HEIGHT + CELL_HEIGHT // 2
        self.hp = 100
        self.max_hp = 100
        self.timer = 0
        
        if plant_type == "sunflower":
            self.hp = 80
            self.max_hp = 80
            self.color = YELLOW
            self.shoot_cooldown = 300  # 产阳光间隔
        elif plant_type == "peashooter":
            self.color = GREEN
            self.shoot_cooldown = 100  # 射击间隔
        elif plant_type == "wallnut":
            self.hp = 400
            self.max_hp = 400
            self.color = BROWN
            self.shoot_cooldown = 0
    
    def update(self):
        self.timer += 1
    
    def can_shoot(self):
        if self.type == "wallnut":
            return False
        if self.timer >= self.shoot_cooldown:
            self.timer = 0
            return True
        return False
    
    def draw(self, surface):
        # 绘制植物主体
        if self.type == "sunflower":
            # 向日葵 - 黄色圆形带花瓣
            pygame.draw.circle(surface, self.color, (int(self.x), int(self.y)), 25)
            for i in range(8):
                angle = i * 45
                rad = math.radians(angle)
                px = self.x + math.cos(rad) * 35
                py = self.y + math.sin(rad) * 35
                pygame.draw.circle(surface, ORANGE, (int(px), int(py)), 10)
            pygame.draw.circle(surface, BROWN, (int(self.x), int(self.y)), 12)
        elif self.type == "peashooter":
            # 豌豆射手 - 绿色圆形带炮管
            pygame.draw.circle(surface, self.color, (int(self.x), int(self.y)), 25)
            pygame.draw.ellipse(surface, LIGHT_GREEN, (self.x + 10, self.y - 8, 30, 16))
            pygame.draw.circle(surface, WHITE, (int(self.x - 8), int(self.y - 8)), 6)
            pygame.draw.circle(surface, BLACK, (int(self.x - 8), int(self.y - 8)), 3)
            pygame.draw.circle(surface, WHITE, (int(self.x + 8), int(self.y - 8)), 6)
            pygame.draw.circle(surface, BLACK, (int(self.x + 8), int(self.y - 8)), 3)
        elif self.type == "wallnut":
            # 坚果墙 - 棕色圆形
            pygame.draw.circle(surface, self.color, (int(self.x), int(self.y)), 30)
            pygame.draw.arc(surface, (100, 50, 0), (self.x - 20, self.y - 15, 40, 30), 0.5, 2.5, 3)
            pygame.draw.arc(surface, (100, 50, 0), (self.x - 15, self.y + 5, 30, 20), 3.5, 5.5, 3)
        
        # 血条
        if self.hp < self.max_hp:
            hp_width = 40 * (self.hp / self.max_hp)
            pygame.draw.rect(surface, RED, (self.x - 20, self.y - 45, 40, 6))
            pygame.draw.rect(surface, GREEN, (self.x - 20, self.y - 45, hp_width, 6))

class Zombie:
    def __init__(self, row):
        self.row = row
        self.x = WIDTH + 50
        self.y = GRID_OFFSET_Y + row * CELL_HEIGHT + CELL_HEIGHT // 2
        self.hp = 100
        self.max_hp = 100
        self.speed = 0.5
        self.damage = 10
        self.eating = False
        self.eat_timer = 0
        self.color = GRAY
    
    def update(self):
        if not self.eating:
            self.x -= self.speed
        else:
            self.eat_timer += 1
    
    def draw(self, surface):
        # 身体
        pygame.draw.rect(surface, self.color, (int(self.x) - 20, int(self.y) - 35, 40, 70))
        # 头
        pygame.draw.circle(surface, SKIN, (int(self.x), int(self.y) - 45), 20)
        # 眼睛
        pygame.draw.circle(surface, RED, (int(self.x) - 6, int(self.y) - 48), 5)
        pygame.draw.circle(surface, RED, (int(self.x) + 6, int(self.y) - 48), 5)
        pygame.draw.circle(surface, BLACK, (int(self.x) - 6, int(self.y) - 48), 2)
        pygame.draw.circle(surface, BLACK, (int(self.x) + 6, int(self.y) - 48), 2)
        # 领带
        pygame.draw.polygon(surface, RED, [
            (self.x - 5, self.y - 25),
            (self.x + 5, self.y - 25),
            (self.x, self.y - 15)
        ])
        # 手
        pygame.draw.rect(surface, SKIN, (int(self.x) - 30, int(self.y) - 10, 10, 30))
        pygame.draw.rect(surface, SKIN, (int(self.x) + 20, int(self.y) - 10, 10, 30))
        
        # 血条
        hp_width = 40 * (self.hp / self.max_hp)
        pygame.draw.rect(surface, RED, (self.x - 20, self.y - 65, 40, 6))
        pygame.draw.rect(surface, GREEN, (self.x - 20, self.y - 65, hp_width, 6))

class Pea:
    def __init__(self, x, y, row):
        self.x = x
        self.y = y
        self.row = row
        self.speed = 8
        self.damage = 20
    
    def update(self):
        self.x += self.speed
    
    def draw(self, surface):
        pygame.draw.circle(surface, LIGHT_GREEN, (int(self.x), int(self.y)), 8)
        pygame.draw.circle(surface, GREEN, (int(self.x), int(self.y)), 5)

class Sun:
    def __init__(self, x, y, target_y=None):
        self.x = x
        self.y = y
        self.target_y = target_y if target_y else y + 100
        self.speed = 2
        self.value = SUN_VALUE
        self.collected = False
    
    def update(self):
        if self.y < self.target_y:
            self.y += self.speed
    
    def draw(self, surface):
        pygame.draw.circle(surface, YELLOW, (int(self.x), int(self.y)), 20)
        pygame.draw.circle(surface, ORANGE, (int(self.x), int(self.y)), 15)
        text = font_medium.render(str(self.value), True, BLACK)
        surface.blit(text, (int(self.x) - 10, int(self.y) - 10))

def get_grid_pos(mouse_x, mouse_y):
    """将鼠标位置转换为网格坐标"""
    col = (mouse_x - GRID_OFFSET_X) // CELL_WIDTH
    row = (mouse_y - GRID_OFFSET_Y) // CELL_HEIGHT
    if 0 <= row < ROWS and 0 <= col < COLS:
        return int(row), int(col)
    return None, None

def main():
    # 游戏状态
    sun = 150  # 初始阳光
    plants = []
    zombies = []
    peas = []
    suns = []
    selected_plant = None
    game_over = False
    win = False
    
    # 生成僵尸的计时器
    zombie_spawn_timer = 0
    zombie_spawn_delay = 300  # 初始生成间隔
    zombies_spawned = 0
    max_zombies = 50
    
    # 自然阳光生成
    sun_spawn_timer = 0
    
    # 植物卡片
    cards = [
        {"type": "sunflower", "cost": 50, "color": YELLOW, "name": "向日葵"},
        {"type": "peashooter", "cost": 100, "color": GREEN, "name": "豌豆射手"},
        {"type": "wallnut", "cost": 50, "color": BROWN, "name": "坚果墙"}
    ]
    
    running = True
    while running:
        # 事件处理
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                if event.key == pygame.K_r and game_over:
                    # 重新开始
                    return main()
            
            if event.type == pygame.MOUSEBUTTONDOWN:
                mx, my = pygame.mouse.get_pos()
                
                if event.button == 1:  # 左键
                    if not game_over:
                        # 检查是否点击了植物卡片
                        for i, card in enumerate(cards):
                            card_rect = pygame.Rect(20, 100 + i * 90, 100, 80)
                            if card_rect.collidepoint(mx, my):
                                if sun >= card["cost"]:
                                    selected_plant = card["type"]
                                break
                        
                        # 检查是否点击了阳光
                        for sun_obj in suns[:]:
                            dist = math.sqrt((mx - sun_obj.x)**2 + (my - sun_obj.y)**2)
                            if dist < 30:
                                sun += sun_obj.value
                                suns.remove(sun_obj)
                                break
                        
                        # 种植植物
                        if selected_plant:
                            row, col = get_grid_pos(mx, my)
                            if row is not None and col is not None:
                                # 检查格子是否已有植物
                                occupied = any(p.row == row and p.col == col for p in plants)
                                if not occupied:
                                    cost = next(c["cost"] for c in cards if c["type"] == selected_plant)
                                    if sun >= cost:
                                        plants.append(Plant(row, col, selected_plant))
                                        sun -= cost
                                        selected_plant = None
                    
                    # 取消选择
                    if pygame.Rect(20, 400, 100, 40).collidepoint(mx, my):
                        selected_plant = None
            
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:  # 右键取消
                selected_plant = None
        
        if not game_over:
            # 生成自然阳光
            sun_spawn_timer += 1
            if sun_spawn_timer >= 600:  # 每10秒
                suns.append(Sun(random.randint(GRID_OFFSET_X, WIDTH - 50), 50))
                sun_spawn_timer = 0
            
            # 生成僵尸
            if zombies_spawned < max_zombies:
                zombie_spawn_timer += 1
                if zombie_spawn_timer >= zombie_spawn_delay:
                    row = random.randint(0, ROWS - 1)
                    zombies.append(Zombie(row))
                    zombies_spawned += 1
                    zombie_spawn_timer = 0
                    # 逐渐加快生成速度
                    zombie_spawn_delay = max(150, zombie_spawn_delay - 2)
            
            # 更新植物
            for plant in plants:
                plant.update()
                
                if plant.can_shoot():
                    if plant.type == "sunflower":
                        # 产生阳光
                        suns.append(Sun(plant.x, plant.y - 30, plant.y + 20))
                    elif plant.type == "peashooter":
                        # 检查同一行是否有僵尸
                        for zombie in zombies:
                            if zombie.row == plant.row and zombie.x > plant.x:
                                peas.append(Pea(plant.x + 20, plant.y, plant.row))
                                break
            
            # 更新僵尸
            for zombie in zombies[:]:
                zombie.update()
                
                # 检查是否到达房子
                if zombie.x < GRID_OFFSET_X - 50:
                    game_over = True
                    win = False
                
                # 检查是否碰到植物
                zombie.eating = False
                for plant in plants[:]:
                    if plant.row == zombie.row:
                        dist = abs(zombie.x - plant.x)
                        if dist < 40:
                            zombie.eating = True
                            if zombie.eat_timer >= 30:  # 每0.5秒咬一口
                                plant.hp -= zombie.damage
                                zombie.eat_timer = 0
                                if plant.hp <= 0:
                                    plants.remove(plant)
                                    zombie.eating = False
                            break
            
            # 更新豌豆
            for pea in peas[:]:
                pea.update()
                
                # 检查是否击中僵尸
                hit = False
                for zombie in zombies[:]:
                    if zombie.row == pea.row:
                        dist = math.sqrt((pea.x - zombie.x)**2 + (pea.y - zombie.y)**2)
                        if dist < 30:
                            zombie.hp -= pea.damage
                            hit = True
                            if zombie.hp <= 0:
                                zombies.remove(zombie)
                            break
                
                if hit or pea.x > WIDTH:
                    peas.remove(pea)
            
            # 更新阳光
            for sun_obj in suns:
                sun_obj.update()
            
            # 检查胜利条件
            if zombies_spawned >= max_zombies and len(zombies) == 0:
                game_over = True
                win = True
        
        # 绘制
        screen.fill((100, 150, 100))  # 草地背景
        
        # 绘制草坪网格
        for row in range(ROWS):
            for col in range(COLS):
                x = GRID_OFFSET_X + col * CELL_WIDTH
                y = GRID_OFFSET_Y + row * CELL_HEIGHT
                color = (100 + (row + col) % 2 * 20, 160 + (row + col) % 2 * 20, 80 + (row + col) % 2 * 20)
                pygame.draw.rect(screen, color, (x, y, CELL_WIDTH, CELL_HEIGHT))
                pygame.draw.rect(screen, DARK_GREEN, (x, y, CELL_WIDTH, CELL_HEIGHT), 1)
        
        # 绘制房子区域
        pygame.draw.rect(screen, BROWN, (0, GRID_OFFSET_Y, GRID_OFFSET_X, ROWS * CELL_HEIGHT))
        pygame.draw.rect(screen, (100, 50, 0), (20, GRID_OFFSET_Y + 20, 80, ROWS * CELL_HEIGHT - 40))
        
        # 绘制植物卡片区域
        pygame.draw.rect(screen, (50, 50, 50), (10, 90, 120, 280))
        for i, card in enumerate(cards):
            card_rect = pygame.Rect(20, 100 + i * 90, 100, 80)
            # 卡片背景
            color = card["color"] if sun >= card["cost"] else (80, 80, 80)
            if selected_plant == card["type"]:
                pygame.draw.rect(screen, YELLOW, card_rect.inflate(4, 4))
            pygame.draw.rect(screen, color, card_rect)
            pygame.draw.rect(screen, WHITE, card_rect, 2)
            
            # 卡片文字
            name_text = font_small.render(card["name"], True, BLACK)
            screen.blit(name_text, (card_rect.centerx - name_text.get_width()//2, card_rect.y + 10))
            cost_text = font_medium.render(str(card["cost"]), True, BLACK)
            screen.blit(cost_text, (card_rect.centerx - cost_text.get_width()//2, card_rect.y + 45))
        
        # 取消选择按钮
        cancel_rect = pygame.Rect(20, 400, 100, 40)
        pygame.draw.rect(screen, RED if selected_plant else GRAY, cancel_rect)
        pygame.draw.rect(screen, WHITE, cancel_rect, 2)
        cancel_text = font_small.render("取消", True, WHITE)
        screen.blit(cancel_text, (cancel_rect.centerx - cancel_text.get_width()//2, cancel_rect.centery - 10))
        
        # 绘制阳光数
        sun_rect = pygame.Rect(20, 20, 150, 50)
        pygame.draw.rect(screen, (50, 50, 50), sun_rect)
        pygame.draw.rect(screen, YELLOW, sun_rect, 3)
        sun_text = font_large.render(f"☀ {sun}", True, YELLOW)
        screen.blit(sun_text, (40, 30))
        
        # 绘制游戏对象
        for plant in plants:
            plant.draw(screen)
        for zombie in zombies:
            zombie.draw(screen)
        for pea in peas:
            pea.draw(screen)
        for sun_obj in suns:
            sun_obj.draw(screen)
        
        # 绘制鼠标预览
        if selected_plant:
            mx, my = pygame.mouse.get_pos()
            row, col = get_grid_pos(mx, my)
            if row is not None and col is not None:
                x = GRID_OFFSET_X + col * CELL_WIDTH + CELL_WIDTH // 2
                y = GRID_OFFSET_Y + row * CELL_HEIGHT + CELL_HEIGHT // 2
                pygame.draw.circle(screen, WHITE, (int(x), int(y)), 30)
                pygame.draw.circle(screen, next(c["color"] for c in cards if c["type"] == selected_plant), 
                                 (int(x), int(y)), 25)
        
        # 游戏结束画面
        if game_over:
            overlay = pygame.Surface((WIDTH, HEIGHT))
            overlay.set_alpha(180)
            overlay.fill(BLACK)
            screen.blit(overlay, (0, 0))
            
            if win:
                text = font_large.render("胜利！", True, GREEN)
            else:
                text = font_large.render("僵尸吃掉了你的脑子！", True, RED)
            screen.blit(text, (WIDTH//2 - text.get_width()//2, HEIGHT//2 - 50))
            
            restart_text = font_medium.render("按 R 重新开始", True, WHITE)
            screen.blit(restart_text, (WIDTH//2 - restart_text.get_width()//2, HEIGHT//2 + 20))
        
        # 操作提示
        hint_text = font_small.render("点击卡片选择植物 | 点击草地种植 | 点击阳光收集 | 右键取消", True, WHITE)
        screen.blit(hint_text, (GRID_OFFSET_X, HEIGHT - 30))
        
        pygame.display.flip()
        clock.tick(60)
    
    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    main()