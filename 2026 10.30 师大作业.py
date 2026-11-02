def get_array(array_name):
    while True: 
        A = input(f"(Put a space between each number)"
            "give me five numbers to fill Array({array_name}): ")
        part = A.split()

        if len(part) != 5:
            print("Error: Please enter exactly 5 numbers.")
            continue 

        array = []
        is_valid = True
        
        for i in part:
            try:
                number = int(i)
                array.append(number)
            except ValueError:
                print('give me only numbers')
                is_valid = False
                break 
        
        if is_valid:
            return array
A = get_array('A')
B = get_array('B')
print("Array A :", A)
print("Array B :", B)
C = []
for i in range(10):
    if i<5:
        C.append(A[i])
    else:
        C.append(B[i-5]) 
print('Array C = A+B :',C)           

    
