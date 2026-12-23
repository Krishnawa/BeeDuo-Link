# Ask a car for its engine speed with OBD-II.
# Needs: a car on port B, and "Allow sending" ticked for port B.

# 7DF means "to every computer in the car".
# 02 = two bytes follow, 01 = live data, 0C = engine speed.
send("7DF", "02 01 0C", port="B")

answer = wait_for("7E8", seconds=2, port="B")   # the engine computer answers with 7E8

if answer is None:
    print("No answer. Is the ignition on?")
else:
    print("The bytes are:", answer.data.hex(" "))
    print("That means:", answer.values["Engine speed"], "rpm")

    # The same, worked out by hand. The speed is in bytes 3 and 4.
    print("By hand:", (answer.data[3] * 256 + answer.data[4]) / 4, "rpm")

check("The car answers", answer is not None)
