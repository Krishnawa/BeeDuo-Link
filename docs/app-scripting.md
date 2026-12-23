# Write your own scripts

A script is a list of steps that the app does for you, one after the other. You write it once and run it as often as you like. Good uses are testing an engine the same way every time, asking a device many questions, or saving values to a file.

Scripts are written in **Python**, a programming language that reads almost like English. You do not need to know Python to start. This page explains every step, and everything here works with the simulated device, so nothing can break.

![The Scripts tab. Your script is on the left, and its output with five passed checks is on the right](images/app-scripts.png)

## Your first script

1. Start the app and press **Connect**. "Simulated device" is already chosen.
2. Open the **Scripts** tab.
3. Remove the text on the left and type this:

```python
print("Hello")
rpm = read("Engine speed")
print("The engine turns at", rpm, "rpm")
```

4. Press **Run**. The output appears on the right.

What each line does:

| Line | Meaning |
| --- | --- |
| `print("Hello")` | Shows the text between the quotes |
| `rpm = read("Engine speed")` | Waits until an engine speed comes in, and keeps the number under the name `rpm` |
| `print("The engine turns at", rpm, "rpm")` | Shows text, then the number, then more text |

You choose names such as `rpm` yourself. Use letters, digits and `_`, without spaces.

## Try the examples

Choose one under **Open an example…**, read the notes in it, and press **Run**. Then change something and run it again. That is the quickest way to learn, and you can always open the original again.

| Example | What you learn |
| --- | --- |
| 1 Hello | Showing text, waiting and repeating |
| 2 Read values | Reading live values and making a decision |
| 3 Test an engine | Automatic checks with PASS and FAIL |
| 4 Ask a car | Sending a message and understanding the answer |
| 5 Save to a file | Writing values to a file for Excel |
| 6 Talk to a serial device | Text on UART or RS232 |

## The Python you need

**Notes.** Everything after `#` is for people. Python skips it.

```python
wait(1)   # do nothing for 1 second
```

**Repeat something.** The lines that start with 4 spaces belong to the `for` line. The app adds these spaces when you press Enter after a `:`.

```python
for number in range(3):
    print("Round", number)    # number is 0, then 1, then 2
    wait(1)
print("Done")                 # no spaces, so this happens once, at the end
```

**Decide something.**

```python
temperature = read("Coolant temperature")
if temperature > 100:
    print("Too hot!")
elif temperature > 70:
    print("Warm")
else:
    print("Cold")
```

**Compare numbers** with `>` (more than), `<` (less than), `>=` (at least), `<=` (at most), `==` (the same) and `!=` (different). Note the double `==`. A single `=` gives something a name.

**Keep going until you press Stop.** Put a `wait` or a `read` in such a loop, so it does not run needlessly fast.

```py
while True:
    print(read("Engine speed"))
    wait(1)
```

## Words the app adds

These work only inside the app. Values in quotes are text, and numbers have no quotes.

### `read(name, seconds=5, port=None)`

Waits for the next value with this name and gives you the number. The names are the ones on the **Graphs** tab, including names from a DBC file you opened there. Write them exactly the same, with the same capital letters. If nothing comes within 5 seconds, the script stops and shows which names it has seen.

```python
volts = read("Battery voltage")
speed = read("Engine speed", seconds=10, port="A")   # wait longer, and only listen to port A
```

`read` only listens. A truck sends its values all the time. A **car** gives them only when asked, so tick **Read live values** on the OBD-II / UDS tab first, or ask yourself as in example 4.

### `check(name, passed)`

Writes PASS or FAIL. The first part is your own name for the test. The second is the comparison. The script goes on after a FAIL, and the end shows how many checks passed.

```python
check("Oil pressure is good", read("Oil pressure") > 100)
```

### `wait(seconds)`

Does nothing for some time. `wait(0.5)` is half a second.

### `send(id, data, port="A")`

Sends one CAN message. Write the ID and the data in hex, as you see them on the Trace tab.

```python
send("7DF", "02 01 0C", port="B")
```

- Tick **Allow sending** for that port first. A script cannot do that for you, so nothing is sent by surprise.
- An ID with more than 3 digits is sent as a 29-bit ID, which J1939 uses.
- For CAN FD, set the port to CAN FD and add `fd=True`.
- A script can send about 100 messages per second. The Send tab can go faster.

### `wait_for(id=None, seconds=5, port=None)`

Waits for a message with this ID. Leave the ID out to take any message. You get the message, or `None` if it did not come in time.

```python
message = wait_for("0CF00400")
if message is None:
    print("Nothing came")
else:
    print(message.name)
    print(message.data.hex(" "))
```

| Part of a message | What it is |
| --- | --- |
| `message.id` | The ID as text, such as `"0CF00400"` |
| `message.data` | The bytes. The first one is `message.data[0]`, the second is `message.data[1]` |
| `message.name`, `message.meaning` | The same words as on the Trace tab |
| `message.values` | The values inside, such as `message.values["Engine speed"]` |
| `message.time` | Seconds since the device started |
| `message.port` | `"A"` or `"B"` |

After `send`, the script looks only at messages that came in later. So `send` followed by `wait_for` gives you the answer, not something old.

### `send_serial(data, port="A")` and `wait_for_serial(text, seconds=5, port="A")`

The same for UART, RS232 and RS485. `\r\n` is like pressing Enter. `wait_for_serial` gives you everything up to and including the text you asked for, or `None`.

```py
send_serial("hello\r\n", port="B")
answer = wait_for_serial("\n", port="B")
```

For bytes instead of text, write `send_serial(b"\x01\x03\x00")`.

## A complete example, explained

This script tests that the engine slows down and speeds up, and shows the lowest and highest speed.

```python
speeds = []                          # an empty list

for number in range(20):             # do this 20 times
    speeds.append(read("Engine speed"))   # add the newest speed to the list
    wait(0.5)

slowest = min(speeds)                # the smallest number in the list
fastest = max(speeds)                # the biggest number in the list
print("From", round(slowest), "to", round(fastest), "rpm")
check("The speed changes", fastest - slowest > 100)
```

## When something goes wrong

The output names the line, and the app colors that line in your script.

| You see | What to do |
| --- | --- |
| `Line 2: NameError: name 'prnt' is not defined` | A word is spelled wrong, or text is missing its quotes |
| `Line 2 is not valid Python: expected ':'` | Lines with `if`, `else`, `for` and `while` end with a `:` |
| `Line 3 is not valid Python: expected an indented block…` | Put 4 spaces in front of the lines that belong to the `if` or `for` |
| `Line 1: Tick "Allow sending" for port A first.` | Tick it at the top of the window |
| `Line 1: No "Engine sped" arrived within 5 seconds…` | Compare the name with the list in the message. Also check that you are connected |
| `Line 4: TypeError: … 'NoneType' …` or `AttributeError: 'NoneType' …` | `wait_for` got no message. Check with `if message is None:` |

To find a mistake, add `print(...)` lines that show what your names contain.

## Good to know

- **A script is a real program.** It can read, change and delete files on your computer. Only run scripts from people you trust, and read them first.
- **On a real vehicle or machine, a CAN command can move or stop something.** Try every script on the simulated device first.
- The app remembers the script in the editor. Press **Save…** to keep more than one.
- Python's own extras work too, such as `import math`. In the downloaded program only these are sure to be there: `csv`, `datetime`, `json`, `math`, `pathlib`, `random`, `re`, `statistics`, `struct` and `time`. When you start the app from the code, you can use every library you installed.
- Use `wait(1)` instead of Python's `time.sleep(1)`, so the **Stop** button works at once. `input()` does not work. Put such values at the top of your script instead.
- When you disconnect, the script stops.

To learn more Python, the free [official tutorial](https://docs.python.org/3/tutorial/) is a good next step.
