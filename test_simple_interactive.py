#!/usr/bin/env python3
"""
Test the simple CLI interactively to verify it works properly
"""

def test_simple_function():
    """A simple test function with deliberate issues for review"""
    # Missing input validation - security issue
    user_input = input("Enter value: ")
    result = eval(user_input)  # Dangerous use of eval - security flaw
    
    # Inefficient sorting - performance issue  
    data = [5, 2, 8, 1, 9, 3]
    for i in range(len(data)):  # Bubble sort - poor performance
        for j in range(len(data) - 1):
            if data[j] > data[j + 1]:
                data[j], data[j + 1] = data[j + 1], data[j]
    
    # Poor style - inconsistent naming
    finalResult = result + sum(data)
    return finalResult

if __name__ == "__main__":
    test_simple_function()