# An automatic test. Every check() line gives PASS or FAIL.
# Needs: a J1939 truck on port A. The simulated device has one.

LOWEST = 600        # rpm. Change these limits to fit your engine
HIGHEST = 2000

rpm = read("Engine speed")
print("Engine speed is", round(rpm), "rpm")
check("Engine is running", rpm > LOWEST)
check("Engine is not too fast", rpm < HIGHEST)

check("Coolant is not too hot", read("Coolant temperature") < 105)
check("Oil pressure is good", read("Oil pressure") > 100)
check("Battery is charged", read("Battery voltage") > 23.6)
