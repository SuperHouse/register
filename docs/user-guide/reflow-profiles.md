# Reflow Profiles

A reflow profile has two parts:

- The **target curve** and the **process window**: the board temperature over time that a solder
  paste needs, and the limits for it. Both come from the paste datasheet. They are the same for
  every oven.
- The **oven settings**: the zone setpoints and the belt speed that give that curve on one type of
  oven. You find them with test runs and a temperature probe. They do not carry over to another
  type of oven.

The Register stores profiles. It does not control an oven.

Only staff users can see or edit reflow profiles.

## Adding a profile

1. Click **Reflow Profiles** in the sidebar, then click **Add Profile**.
2. Enter the name, the paste, the alloy and the liquidus temperature (217 °C for SAC305). Click
   **Add Profile**.
3. Enter the points of the target curve. The first point is at 0 s. Each other point ends a phase:
   Heat, Soak, Spike or Cool. Click **Add Point** for another row. The order of the rows does not
   matter.
4. Enter the process window. Leave the four soak values empty if the profile has no soak.
5. Click **Save Draft**.
6. On the profile page, check the curve. Then click **Save as New Version**.

If the curve is not complete, the profile page says what is missing. You can keep an incomplete
draft, but you cannot save it as a version.

## Draft and saved versions

The target curve and each set of oven settings have their own versions. A version is either a
**draft** or a **saved** version, as for [Test Suites](test-suites.md#draft-and-saved-versions).

- A saved version never changes. The latest saved version has the **Current** badge.
- When you change a saved version, the Register makes a new draft, one version number higher.
- **Save as New Version** makes the draft the current version. You can add a note about what
  changed.
- **Discard Draft** deletes the draft. You cannot undo this.

Open **Version history** to see the old versions. For oven settings, the list also shows if a version
was made in the Register or on an oven, and by whom.

The name, paste, alloy, liquidus and notes of a profile have no versions. Change them with
**Edit Details**.

## Oven settings

Save a version of the target curve first. Oven settings are always made for a saved curve.

1. On the profile page, click **Add Oven Settings**.
2. Enter a name, such as "Trial 1", and choose the type of oven.
3. Enter a setpoint for each zone. The zones are shown as they are in the oven: top heaters above
   the belt, bottom heaters below it, and the entry on the left. Enter 0 to turn a zone off.
4. Enter the belt speed in Hz. Click **Save Draft**.
5. Click **Save as New Version**.

A profile can have more than one set of settings for the same type of oven. Keep a set that is
known to be good, and tune another one.

**Target curve** shows which version of the curve the settings were made for. It does not change when
the curve gets a new version. Choose the new version in **Edit Setpoints** after you check that the
settings are right for it.

## Ovens

Click **Ovens** in the sidebar to manage the ovens. Each oven has a type and its own API key.

To make a key, edit the oven and click **Generate Key**. **Regenerate Key** replaces the key, and the
old key stops working immediately.

An oven uses its key to check operator logins, to get the saved settings for its type, and to upload
its runs and the settings that were saved on it. If the Register has a newer version or a draft of the
same settings, the settings from the oven become a new set. Nothing is overwritten. See the
[API Reference](../api/reference.md#reflow-ovens).

## Oven types

An oven type is a model of oven: the number of heater zones, where each one is, the highest setpoint
and the belt speed range. Oven types are in **Settings**. The Torch R350 is already there.

You cannot change the number of zones after oven settings exist for the type. Add another oven type
instead.
