# Read values from a truck engine and write them down.
# Needs: a J1939 truck on port A. The simulated device has one.

for number in range(5):                     # do this 5 times
    rpm = read("Engine speed")              # wait for the next engine speed
    print("Engine speed:", round(rpm), "rpm")
    wait(1)

temperature = read("Coolant temperature")
if temperature > 70:
    print("The engine is warm:", temperature, "°C")
else:
    print("The engine is still cold:", temperature, "°C")
