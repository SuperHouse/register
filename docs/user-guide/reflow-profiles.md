# Reflow Profiles

A reflow profile has two parts:

- The **target curve**: the board temperature over time that a solder paste needs. It comes from the
  paste datasheet, and is the same for every oven.
- The **oven settings**: the zone setpoints and the belt speed that give that curve on one type of
  oven. You find them with test runs and a temperature probe. They do not carry over to another
  type of oven.

The Register stores profiles. It does not control an oven.

Only staff users can see or edit reflow profiles.

## Adding a profile

1. Click **Reflow** in the sidebar. On the **Profiles** tab, click **Add Profile**.
2. Enter the name, the paste, the alloy and the liquidus temperature (217 °C for SAC305).
3. Enter a temperature and a time for each phase of the target curve: **Heat**, **Soak**, **Spike**
   and **Cool**. The temperature is that of the board at the end of the phase. The time is when the
   board gets there, in seconds from the start of the curve. The curve starts at 25 °C.
4. Click **Add Profile**.

Each time must be later than the one before it, and the spike must be the highest temperature.

The profile page shows the curve, and the time above liquidus and the time from 40 °C to the peak that
it gives. Compare them with the paste datasheet.

To change a profile, click **Edit**. The Register keeps no old versions of a profile. Sessions that are
already in the Register are then compared with the changed curve.

## Adding oven settings

1. On the profile page, click **Add Oven Settings**.
2. Enter a name, such as "Trial 1", and choose the type of oven.
3. Enter a setpoint for each zone. The zones are shown as they are in the oven: top heaters above
   the belt, bottom heaters below it, and the entry on the left. Enter 0 to turn a zone off.
4. Enter the belt speed in Hz. Click **Save Draft**.
5. Click **Save as New Version**.

A profile can have more than one set of settings for the same type of oven. Keep a set that is
known to be good, and tune another one.

### Draft and saved versions

Oven settings have versions, because you tune them. A version is either a **draft** or a **saved**
version, as for [Test Suites](test-suites.md#draft-and-saved-versions).

- A saved version never changes. The latest saved version has the **Current** badge.
- When you change a saved version, the Register makes a new draft, one version number higher.
- **Save as New Version** makes the draft the current version. You can add a note about what
  changed.
- **Discard Draft** deletes the draft. You cannot undo this.

Open **Version history** to see the old versions, if each one was made in the Register or on an oven,
and by whom.

## Ovens

Click **Reflow** in the sidebar, then the **Ovens** tab, to manage the ovens. Each oven has a type and its own API key.

To make a key, edit the oven and click **Generate Key**. **Regenerate Key** replaces the key, and the
old key stops working immediately.

An oven uses its key to check operator logins, to get the saved settings for its type, and to upload
its sessions and the settings that were saved on it. If the Register has a newer version or a draft of the
same settings, the settings from the oven become a new set. Nothing is overwritten. See
[Reflow Log](reflow-log.md) and the
[API Reference](../api/reference.md#reflow-ovens).

## Oven types

An oven type is a model of oven: the number of heater zones, where each one is, the highest setpoint
and the belt speed range. Oven types are in **Settings**. The Torch R350 is already there.

You cannot change the number of zones after oven settings exist for the type. Add another oven type
instead.
