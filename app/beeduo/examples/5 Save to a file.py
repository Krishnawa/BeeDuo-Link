# Save the engine speed to a file that Excel can open.
# Needs: a J1939 truck on port A. The simulated device has one.

import csv
from pathlib import Path

SECONDS = 10
path = Path.home() / "engine speed.csv"      # in your own folder on this computer

with open(path, "w", newline="") as file:
    table = csv.writer(file)
    table.writerow(["Time (s)", "Engine speed (rpm)"])
    for number in range(SECONDS):
        message = wait_for("0CF00400")
        if message is None:
            print("The engine is quiet")
            break
        table.writerow([message.time, message.values["Engine speed"]])
        print(number + 1, "of", SECONDS)
        wait(1)

print("Saved in", path)
