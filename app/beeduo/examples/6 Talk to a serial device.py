# Send text to a serial device and wait for its answer.
# Needs: port B in UART or RS232 mode, and "Allow sending" ticked for port B.

send_serial("hello\r\n", port="B")           # \r\n is like pressing Enter

answer = wait_for_serial("hello", seconds=2, port="B")
print("Received:", answer)
check("The device answers", answer is not None)
