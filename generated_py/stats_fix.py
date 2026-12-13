def average(nums):
    if not nums:
        return 0
    return sum(nums) / len(nums)


def maximum(nums):
    if not nums:
        raise ValueError
    best = nums[0]
    for n in nums[1:]:
        if n > best:
            best = n
    return best


def total(nums):
    return sum(nums)
