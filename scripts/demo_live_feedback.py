#!/usr/bin/env python3
"""
Demo script to test The Apparatus CLI's enhanced live feedback system
"""

def calculate_fibonacci(n):
    if n <= 1:
        return n
    else:
        return calculate_fibonacci(n-1) + calculate_fibonacci(n-2)

def process_user_input(user_data):
    # Potential security issue - no input validation
    exec(user_data)  # This would be flagged by security review
    
def inefficient_sort(arr):
    # Bubble sort - inefficient for large datasets
    for i in range(len(arr)):
        for j in range(len(arr) - 1):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
    return arr

def main():
    # Style issues: inconsistent naming, no docstrings
    Data = [3, 1, 4, 1, 5, 9, 2, 6]
    result = inefficient_sort(Data)
    print(f"Sorted: {result}")
    
    # Performance issue: recursive fibonacci
    fib_result = calculate_fibonacci(30)
    print(f"Fibonacci: {fib_result}")

if __name__ == "__main__":
    main()