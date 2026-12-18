# Reflow Log

A reflow oven uploads each session to the Register after the session ends. You can see how the session went, what
settings it used, and the results of the temperature probe.

Only staff users can see reflow sessions. You cannot add or edit a session in the Register.

## Finding a session

Click **Reflow** in the sidebar, then the **Log** tab. The newest session is first.

Choose an oven, a profile or how the session ended, and click **Filter**. **Clear** shows all sessions again.

You can also see the latest sessions of one oven on its page in the **Ovens** tab, and the sessions that used a
settings version on the page of that version.

| Column       | Meaning                                                                                    |
|--------------|--------------------------------------------------------------------------------------------|
| Heat On      | When the heaters were turned on. Click it to open the session                              |
| Settings     | The settings version, or the name of a draft that was tried on the oven                    |
| Heating      | Time from heat-on to heat-off                                                              |
| To Ready     | Time from heat-on until all zones were at their setpoints. A dash means never              |
| Ended by     | **Stopped** by the operator, **Fault**, or **No open UI**: nobody had the oven's page open |
| Probe Passes | Number of probe passes that the operator saved                                             |

## The session page

### Temperatures

The chart shows each heater zone in grey and the probe (T1) in blue. Choose a zone in **Highlight** to
see it in orange. Move the mouse over a line to see its name and temperature.

The vertical lines show when the oven was turned on, when it was ready, when it stopped, and each
change of the settings (**Rev 2**, **Rev 3**). Blue bands show the probe passes.

**Download CSV** gives the full log from the oven.

### Probe passes

A probe pass is one trip of the temperature probe through the oven. The chart
draws each pass over the target curve of the [reflow profile](reflow-profiles.md), lined up where the
board reaches 40 °C. If there is more than one pass, choose one in **Show** to see it in blue.

The table gives the target from the curve, and for each pass the measured value and its difference
from the target. For example, +3 for the peak means 3 °C too hot. A dash means that the probe did not
give this value.

### Settings as run

The setpoints and belt speed that the oven used. If the operator changed them during the session, the
table lists each change and its time.
