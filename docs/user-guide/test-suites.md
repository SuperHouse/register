# Test Suites

A Test Suite is the list of tests for a [Design](designs.md). It has two parts: **Test Steps**
and **Manual Checks**. A Test Step is an automated action, such as reading a voltage or uploading
firmware. A Manual Check is a plain checklist item for a human operator, such as "Confirm LED
lights up green".

A tester system, such as a Testomatic chassis, runs the Test Steps and shows the Manual Checks to
the operator. The Register does not run the tests itself. It only stores the definition. See
[Test Suite Package Format](../api/test-suite-package.md) for how a tester reads this data.

Only staff users can create or edit a Test Suite.

## Opening a Test Suite

1. Open the [Design](designs.md) detail page for the board.
2. Click the **Test Suite** tab.

The tab shows two cards: **Test Steps** and **Manual Checks**, plus a **Testing** section further
down for firmware and other test-related files.

## Draft and saved versions

Each Test Suite has a version number. A version is either a **draft** or a **saved** version.

- A saved version is locked. It never changes after you save it.
- A draft is the version you are working on now. You can add, edit, reorder, and delete items in
  it freely.

A Design starts with no Test Suite. When you add the first Test Step or Manual Check, the
Register creates version 1 as a draft.

Once you save that draft, it becomes the current saved version. If you then add, edit, reorder,
or delete a step or check, the Register automatically creates a new draft, one version number
higher, and copies the saved version's steps and checks into it first. Your change applies to
this new draft, not to the saved version.

### Saving a draft

Click **Save as New Version** to lock the draft. It becomes the current saved version. This is
the version a tester downloads and runs.

### Discarding a draft

Click **Discard Draft** to delete the draft. This undoes every change made since the last saved
version.

### Version history

If a design has more than one version, click **Version History** to see every past version, with
its step count, check count, and creation date. Click a version to view it. A past version is
read-only. You cannot edit it.

## Test Steps

The Test Steps card lists every step in the current draft or saved version, in the order the
tester runs them. Each step shows its type, its name, and a short summary of its configuration.

### Adding a step

1. In the Test Steps card, select a step type from the dropdown.
2. Click **Add**.
3. Fill in the fields for that step type. See [Test Step types](#test-step-types) below.
4. Click **Save**.

### Editing a step

1. Click the step in the list.
2. Change the fields you need.
3. Click **Save**.

### Reordering steps

Drag a step by the grip handle (⠿) on the left to move it up or down.

### Removing a step

Click the trash icon on a step's row.

### Abort on fail

Each step has an **Abort On Fail** checkbox. When checked, a failed reading on this step stops
the tester from running the remaining steps.

### Include on Test Docket

Each step also has an **Include on Test Docket** checkbox. A step is always run and its result
always recorded regardless of this checkbox — it only controls whether a *passing* step gets its
own line on the printed Test Docket. A failing step is always printed, whatever this is set to.

New steps of these types default to unchecked, since they have nothing useful to add to the
docket — a rig action with no result of its own, or a plain "ok" with no measured value: Delay,
Beep, Control Power Rail, IOMOD Digital Write, IOMOD Analog Write. Every other type defaults to
checked. This is only a starting point for a newly added step — change the checkbox on any step
if you want different behaviour.

### Attaching firmware files

The 4 firmware-upload step types (avrdude, esptool.py, OpenOCD, STM32CubeProgrammer) each show
a file-management section below the main step fields, once you have saved the step:

- The 3 single-file tools (avrdude, OpenOCD, STM32CubeProgrammer) show a **Firmware File**
  section. Choose a file and click **Upload**. Once a file is attached, its name is shown, with
  a **Replace** button (choose a different file and upload again) and a **Remove** button.
- esptool.py shows a **Binary Images** section instead, since it can flash more than one
  binary in a single run, each at its own address. Type the flash address, choose the file, and
  click **Add Image**. Repeat for each binary. Each row has its own **Remove** button. To
  change an image's file or address, remove it and add it again.

Uploading a file always replaces typing a filename by hand — there's no way for the name shown
and the file that's actually bundled into the Test Suite Package to drift apart, since the name
always comes from whatever you uploaded.

Two different steps in the same Test Suite can't attach a file with the same name — the Register
refuses the upload and shows a warning, since the two files would collide when they're bundled
into the download.

### Naming firmware upload steps

A tester reports every firmware-upload step's **name** on the printed Test Docket, as the record
of what firmware ended up on the board — this covers boards with more than one MCU, each uploaded
by its own step, with no single overall "firmware version" to report instead. Name each of these
steps after what it uploads, for example "Firmware v8.1.1" or "IO Expander v1.3", not a generic
label like "Upload Firmware" — the name is exactly what appears on the docket. If a step uploads a
test or bootloader image that a later step replaces before testing finishes, both steps' names are
reported, so name the earlier one accordingly too (for example "Test image") rather than leaving it
looking like the final firmware version.

## Test Step types

Every step type is listed below, with its configuration fields as they appear on the edit page.
A field marked **Required** must have a value. A field marked **Optional** can be left blank.

### Delay

Waits before running the next step.

| Field | Required | Description |
|---|---|---|
| Delay (ms) | Yes | How long to wait, in milliseconds |

### Upload Firmware (avrdude)

Uploads a firmware image using avrdude. Attach the firmware file itself using the **Firmware
File** section — see [Attaching firmware files](#attaching-firmware-files) above.

| Field | Required | Description |
|---|---|---|
| Serial Port / Device | Yes | The serial port or device identifier to upload through |
| Programmer Type | Yes | avrdude's programmer type, for example "arduino" |
| Target MCU | Yes | The target chip's signature, for example "atmega328p" |
| Baud Rate | No | The upload connection's speed |

### Upload Firmware (esptool.py)

Uploads one or more firmware images using esptool.py. Unlike the other upload tools, this step
can flash several binaries in one run, each at its own address in flash memory. Attach the
images using the **Binary Images** section — see
[Attaching firmware files](#attaching-firmware-files) above.

| Field | Required | Description |
|---|---|---|
| Serial Port / Device | Yes | The serial port or device identifier to upload through |
| Chip | Yes | The target chip, for example "esp32" |
| Baud Rate | No | The upload connection's speed |

### Upload Firmware (OpenOCD)

Uploads a firmware image using OpenOCD. Unlike avrdude and esptool.py, OpenOCD does not connect
through a serial port. It selects the debug probe and target through config files instead.
Attach the firmware file itself using the **Firmware File** section — see
[Attaching firmware files](#attaching-firmware-files) above.

| Field | Required | Description |
|---|---|---|
| Interface Config File | Yes | OpenOCD's interface config file, for example "interface/stlink.cfg" |
| Target Config File | Yes | OpenOCD's target config file, for example "target/stm32f4x.cfg" |
| Adapter Serial | No | The serial number of one specific debug adapter, when more than one is connected |
| Flash Address | No | The address to start flashing at |

### Upload Firmware (STM32CubeProgrammer)

Uploads a firmware image using STM32CubeProgrammer. Attach the firmware file itself using the
**Firmware File** section — see [Attaching firmware files](#attaching-firmware-files) above.

| Field | Required | Description |
|---|---|---|
| Connection Interface | Yes | SWD, JTAG, UART, or USB DFU |
| Serial Port / Device | No | The debug probe or port identifier. Leave blank to auto-detect |
| Flash Address | No | The address to start flashing at |

### Beep

Sounds a beep, or a sequence of beeps.

| Field | Required | Description |
|---|---|---|
| Duration (ms) | Yes | How long each beep lasts, in milliseconds |
| Count | No | Number of beeps. Leave blank for one beep |

### Read Rail Voltage

Reads a power rail's voltage and checks it falls within a range.

| Field | Required | Description |
|---|---|---|
| Power Rail | Yes | 3.3V, 5V, or 12V |
| Min V | Yes | Lowest acceptable voltage |
| Max V | Yes | Highest acceptable voltage |

### Read Rail Current

Reads a power rail's current draw and checks it falls within a range.

| Field | Required | Description |
|---|---|---|
| Power Rail | Yes | 3.3V, 5V, or 12V |
| Min mA | Yes | Lowest acceptable current |
| Max mA | Yes | Highest acceptable current |

### Read Sensed Voltage

Reads a signal through a voltage divider on an IOMOD analog input, and checks it falls within a
range. Use it for a signal that can be higher than the IOMOD can measure directly, for example a
5 V supply. The two resistors are on the Test Pin Carrier Board of the Test Module.

| Field | Required | Description |
|---|---|---|
| IOMOD | Yes | IOMOD identifier, A through G |
| Pin | Yes | Pin number, 0 through 7 |
| Upper resistor (Ω) | Yes | The resistor between the signal and the IOMOD pin |
| Lower resistor (Ω) | Yes | The resistor between the IOMOD pin and ground |
| Min V | Yes | Lowest acceptable signal voltage, before the divider |
| Max V | Yes | Highest acceptable signal voltage, before the divider |

The tester reads the pin voltage and calculates the signal voltage from the two resistor values.
It averages 8 readings. The step shows the signal voltage, not the raw ADC value.

#### Choosing the divider

The voltage at the pin is `signal × lower ÷ (upper + lower)`. At Max V, this voltage must be
below the full scale of the IOMOD. For the AD5593R IOMOD, the full scale depends on the IOMOD VDD
that is set for the Test Module Type:

| IOMOD VDD | Usable full scale at the pin |
|---|---|
| 3.3 V | 3.13 V |
| 5 V | 4.75 V |

These values are 5% below VDD, because the real VDD can be lower than nominal. If no VDD is set
for the position, the tester uses 3.3 V.

Example: a 5 V supply with a window of 4.75 V to 5.25 V, on a 3.3 V IOMOD. With 10k/10k, the pin
sees 2.63 V at Max V. This is below 3.13 V, so the divider is correct.

If the IOMOD cannot measure Max V through the divider, the step fails before it reads, with the
message "Cannot measure up to …". Change the divider, or check the IOMOD VDD of the Test Module
Type. A reading at the top of the ADC range fails as "over range".

#### Resistor tolerance

Resistor tolerance changes the divider ratio. With 1% resistors, the ratio can be up to about 2%
wrong, so the step reads up to about 2% high or low. Make the Min V and Max V window wider to allow
for this. Example: for a 5 V supply that must be within ±5% (4.75 V to 5.25 V), use 4.65 V to
5.36 V with 1% resistors. Check that the IOMOD can still measure the new Max V.

#### Large resistor values

Before each conversion, the AD5593R charges a sampling capacitor from the IOMOD pin. The divider
must supply this charge. If the resistors are too large, the capacitor does not charge fully, and
the reading moves towards the previous reading on that ADC.

To check a divider, calculate its source resistance: `upper × lower ÷ (upper + lower)`. For
example, 20k/10k gives 6.7 kΩ, and 100k/100k gives 50 kΩ.

- Keep the source resistance at 100 kΩ or less. This value gives a margin of about 10 times below
  the calculated limit (see the basis below).
- If the tester has testomatic-io 0.2.0 or earlier, keep the source resistance at 25 kΩ or less.
  Those versions do not enable the ADC buffer.
- If the divider must be larger, add a 100 nF capacitor from the IOMOD pin to ground on the Test
  Pin Carrier Board. The capacitor supplies the charge. It also makes the pin voltage change
  slowly: after the signal changes, wait at least 10 × source resistance × 100 nF before the step
  reads. For a 1 MΩ source resistance, this is 1 s.
- The divider takes a current of `signal ÷ (upper + lower)` from the board under test. Make sure
  that the signal can supply it.
- The ADC buffer has a dead band of 0 V to 5 mV at the pin. Through a divider, the step cannot
  read a signal below `5 mV × (upper + lower) ÷ lower`. This matters only for a window near 0 V.

When you use a new divider, compare the step's reading with a meter.

Basis (AD5593R data sheet, Rev. H, "Calculating ADC Input Current"): the testomatic-io driver
enables the ADC buffer, so the pin charges 5.8 pF. Without the buffer it charges 28.9 pF. To
settle within half of one 12-bit step, the pin needs 9 time constants. The data sheet guarantees
a track time of only 500 ns. In the tester, the track time is longer: the driver writes the
sequence register, then the register pointer, then reads, so the channel tracks for at least 27
I2C clocks.

| Track time                       | With buffer (5.8 pF) | Without buffer (28.9 pF) |
|----------------------------------|----------------------|--------------------------|
| 500 ns (data sheet minimum)      | 9.6 kΩ               | 1.9 kΩ                   |
| 67.5 µs (27 clocks at 400 kHz)   | 1.3 MΩ               | 259 kΩ                   |
| 270 µs (27 clocks at 100 kHz)    | 5.2 MΩ               | 1 MΩ                     |

The leakage current of an ADC pin is 1 nA, which gives 0.1 mV of error at 100 kΩ.

### Control Power Rail

Turns a power rail on or off.

| Field | Required | Description |
|---|---|---|
| Power Rail | Yes | 3.3V, 5V, or 12V |
| Action | Yes | ON or OFF |

### Python

Runs a block of Python code as the step. The Register checks that the code is valid Python. It
does not run the code itself. A tester system runs it.

| Field | Required | Description |
|---|---|---|
| Python Code | Yes | The Python source code to run |

### IOMOD Analog Read

Reads an analog value from an IOMOD pin, and can check it falls within a range.

| Field | Required | Description |
|---|---|---|
| IOMOD | Yes | IOMOD identifier, A through G |
| Pin | Yes | Pin number, 0 through 7 |
| Expect Min | No | Lowest acceptable reading |
| Expect Max | No | Highest acceptable reading |

### IOMOD Digital Read

Reads a digital value from an IOMOD pin and checks it against an expected value.

| Field | Required | Description |
|---|---|---|
| IOMOD | Yes | IOMOD identifier, A through G |
| Pin | Yes | Pin number, 0 through 7 |
| Expect | Yes | Expected value, 0 or 1 |

### IOMOD Digital Write

Writes a digital value to an IOMOD pin.

| Field | Required | Description |
|---|---|---|
| IOMOD | Yes | IOMOD identifier, A through G |
| Pin | Yes | Pin number, 0 through 7 |
| Write | Yes | Value to write, 0 or 1 |

### IOMOD Analog Write

Writes an analog value to an IOMOD pin.

| Field | Required | Description |
|---|---|---|
| IOMOD | Yes | IOMOD identifier, A through G |
| Pin | Yes | Pin number, 0 through 7 |
| Write | Yes | Value to write |

### LED Spectral Reading

Reads color and light values from an I2C spectral sensor. The sensor can connect directly, or
through a MUX.

| Field | Required | Description |
|---|---|---|
| I2C Addr | Yes | The sensor's I2C address, as hex text, for example `0x29` |
| MUX Chan | Yes | MUX channel, 0 through 7 |
| MUX Addr | No | The MUX's I2C address, as hex text, for example `0x71`. Leave blank if the board has no MUX |
| RMin / RMax | No | Acceptable range for the red channel |
| GMin / GMax | No | Acceptable range for the green channel |
| BMin / BMax | No | Acceptable range for the blue channel |
| LuxMin / LuxMax | No | Acceptable range for brightness (lux) |
| IRMin / IRMax | No | Acceptable range for the infrared channel |

### Operator Intervention

Shows an instruction to a human operator and waits for the operator to act. Unlike the other
step types, it does not take an automated reading.

| Field | Required | Description |
|---|---|---|
| Message | Yes | The instruction text to show the operator |

## Manual Checks

The Manual Checks card lists plain checklist items, shown to the operator alongside the Test
Steps above. A Manual Check has no configuration. It is a single line of text, for example
"Confirm LED lights up green".

### Adding a manual check

1. Type the check's text into the box at the bottom of the Manual Checks card.
2. Click **Add**.

### Editing, reordering, and removing a manual check

- Click a check to edit its text.
- Drag a check by the grip handle (⠿) to reorder it.
- Click the trash icon on a check's row to remove it.

Manual Checks share the same draft and saved version as Test Steps. Adding, editing, reordering,
or deleting a check follows the same draft rules described in
[Draft and saved versions](#draft-and-saved-versions) above.

## Copying a Test Suite from another design

If another design already has a Test Suite, you can copy it instead of building one from scratch.

1. In the **Copy Test Suite from** box, select the source design.
2. Click **Copy Test Suite**.

This appends the source design's current saved Test Steps and Manual Checks to the end of this
design's own lists. It copies each step's full configuration. It does not copy an unsaved draft
from the source design.

## Downloading a Test Suite Package

Click **Download** to download the version shown on the tab as a **Test Suite Package**, a ZIP
file a tester system can read. See [Test Suite Package Format](../api/test-suite-package.md) for
the file layout and field definitions.
