A = input ('give me a array,have 5 number at least:')
part_A = A.split()
i = 0

while i < len(part_A) - 1:
    part_A[i], part_A[i+1] = part_A[i+1], part_A[i]
    i += 2 

print(part_A) 
