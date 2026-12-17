# Reflow Runs

A reflow oven uploads each run to the Register after the run ends. You can see how the run went, what
settings it used, and the results of the temperature probe.

Only staff users can see reflow runs. You cannot add or edit a run in the Register.

## Finding a run

Click **Reflow Runs** in the sidebar. The newest run is first.

Choose an oven, a profile or how the run ended, and click **Filter**. **Clear** shows all runs again.

You can also see the latest runs of one oven on its page in **Ovens**, and the runs that used a
settings version on the page of that version.

| Column       | Meaning                                                                                |
|--------------|----------------------------------------------------------------------------------------|
| Heat On      | When the heaters were turned on. Click it to open the run                              |
| Settings     | The settings version, or the name of a draft that was tried on the oven                |
| Heating      | Time from heat-on to heat-off                                                          |
| To Ready     | Time from heat-on until all zones were at their setpoints. A dash means never          |
| Ended by     | **Stopped** by the operator, **Fault**, or **No open UI**: nobody had the oven's page open |
| Probe Passes | Number of probe passes that the operator saved                                         |

## The run page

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

The setpoints and belt speed that the oven used. If the operator changed them during the run, the
table lists each change and its time.
