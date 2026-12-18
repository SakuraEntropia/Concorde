from collections import Counter
from itertools import combinations
for shift,third in [(0,4),(-3,4),(0,3),(-3,3)]:
    counts=Counter()
    for key in range(12):
        k=[(key+i)%12 for i in (2,5,4)]
        t=[(x+shift)%12 for x in k]
        roots=[key+7+shift,key+7+shift,key+shift]
        s=[(r+x)%12 for r,x in zip(roots,[7,10,third])]
        counts[len(set(map(tuple,(k,t,s))))]+=1
    print(shift,third,counts)
