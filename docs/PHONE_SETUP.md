# Phone setup over USB (optional: history import)

The live link (`textlink`, see `skill/android-texting/reference/pairing.md`) needs no cable. This page is
for importing older history from the phone over USB, and for a count-only check.

Nothing here changes Google Messages or your number. Google Messages stays your texting app.

## Phase 1: count-only check

1. On the phone: **Settings → About phone →** tap **Build number** 7 times.
2. **Settings → System → Developer options →** turn on **USB debugging**.
3. Plug the phone into the PC. Unlock it and tap **Allow** (tick "Always allow from this computer").
4. On the PC:

   ```bash
   textassist phone-check
   ```

   This reports Android version, default texting app, Google Messages version and row **counts** for SMS and
   MMS (including "restricted" rows, which are encrypted RCS on Android 17). It never reads message text.

Pass: the model is your phone, the default app is `com.google.android.apps.messaging`, counts are numbers.

## Phase 2: import your history

**Option A, recommended: SMS Import / Export (open source, F-Droid or GitHub)**

1. Install SMS Import / Export from [F-Droid](https://f-droid.org/packages/com.github.tmo1.sms_ie/) or
   [GitHub releases](https://github.com/tmo1/sms-ie/releases). It does **not** need to be your default app to
   export.
2. Android 17 hides encrypted RCS from apps that are not the default texting app. To let the exporter see those
   RCS copies, run once on the PC (this only grants read access to that one app; undo with `deny`):

   ```bash
   adb shell appops set com.github.tmo1.sms_ie READ_RESTRICTED_MESSAGES allow
   ```

   This grant is reported to work but is not yet tested on your phone. Phase 1 counts tell us whether it is needed.
3. In the app, export **Messages** and **Contacts**. Copy `messages-YYYY-MM-DD.zip` and `contacts-YYYY-MM-DD.json`
   to the PC (USB file transfer or `adb pull`).
4. Import:

   ```bash
   textassist import smsie-contacts contacts-2026-11-19.json
   textassist import smsie-messages messages-2026-11-19.zip
   ```

5. Delete the export files from the phone's Downloads and the PC once imported.

**Option B: adb only (SMS only, no MMS or RCS)**

```bash
textassist import adb-sms --i-approve-reading-messages
```

**Option C, easiest: the live link.** Once `textlink` is paired, it pulls your full history (including RCS)
through the phone with no cable. See `skill/android-texting/reference/pairing.md`.

## Test sends

Only to your approved test number:

```bash
textassist test-number "<your test number>"
```

Then set `mode = "APPROVAL_REQUIRED"` in the settings file (`textassist init` prints its path).
