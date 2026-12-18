"""Run after compare909.py using thresholds 0.5, 2, 4 and 8, from the same folder."""

import csv
from statistics import median

cuts = ["0.5", "2", "4", "8"]
src = [list(csv.reader(open("bridge909-" + t + ".csv")))[1:] for t in cuts]
assert all(len(table) == 239 for table in src)
data = []
for rows in zip(*src):
    assert all(x[:3] == rows[0][:3] and x[5] == rows[0][5] for x in rows)
    z = [(float(x[3]), int(x[6])) for x in rows]
    vals = (
        [(float(rows[0][2]), int(rows[0][5])), z[0]]
        + [(y[0] - x[0], y[1] - x[1]) for x, y in zip(z, z[1:])]
        + [(float(rows[-1][4]), int(rows[-1][7]))]
    )
    data.append(vals)
print("bin   duration_QN   attacks   rate   songs   higher   median_delta")
for i in range(6):
    d = sum(row[i][0] for row in data)
    n = sum(row[i][1] for row in data)
    delta = [
        row[i][1] / row[i][0] - row[0][1] / row[0][0]
        for row in data
        if row[i][0] > 0.00001
    ]
    print(
        i,
        round(d, 3),
        n,
        round(n / d, 4),
        len(delta),
        sum(x > 0 for x in delta),
        round(median(delta), 4),
    )
