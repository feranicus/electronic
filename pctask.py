"""pctask.py - ONE home for the Windows scheduled tasks the ship installs on the operator's PC.

Cowork can no longer create scheduled tasks from a session on this computer, and copying a file or
reading a deck needs no model anyway, so these are plain Task Scheduler entries registered from
committed XML: idempotent (/F replaces our own task by name), StartWhenAvailable (a PC that was off
catches up), RunOnlyIfNetworkAvailable, 15-minute ceiling. Used by cvewatch.py and momtasks.py.
"""
import html
import os
import subprocess
import tempfile


def task_xml(description, python, script, args, at, hourly=False, start_day="2026-12-22"):
    """at = 'HH:MM'. hourly=True repeats every hour, all day, from that minute."""
    repeat = ("<Repetition><Interval>PT1H</Interval><Duration>P1D</Duration>"
              "<StopAtDurationEnd>false</StopAtDurationEnd></Repetition>") if hourly else ""
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>%s</Description></RegistrationInfo>
  <Triggers><CalendarTrigger>%s<StartBoundary>%sT%s:00</StartBoundary><Enabled>true</Enabled>
    <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger></Triggers>
  <Settings><StartWhenAvailable>true</StartWhenAvailable><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <ExecutionTimeLimit>PT15M</ExecutionTimeLimit><Enabled>true</Enabled></Settings>
  <Actions Context="Author"><Exec><Command>%s</Command><Arguments>"%s"%s</Arguments>
    <WorkingDirectory>%s</WorkingDirectory></Exec></Actions>
</Task>
""" % (html.escape(description), repeat, start_day, at, html.escape(python), html.escape(script),
       (" " + html.escape(args)) if args else "", html.escape(os.path.dirname(script)))


def install(name, xml, runner=subprocess.run, is_windows=None, ok_line=None):
    """Register (or refresh) one task. -> a one-line status for the console."""
    if not (os.name == "nt" if is_windows is None else is_windows):
        return "pc task '%s': not Windows - skipped" % name
    fd, path = tempfile.mkstemp(suffix=".xml")
    with os.fdopen(fd, "wb") as fh:
        fh.write(b"\xff\xfe" + xml.encode("utf-16-le"))
    try:
        r = runner(["schtasks", "/Create", "/TN", name, "/XML", path, "/F"], capture_output=True, timeout=60)
        ok = r.returncode == 0
        msg = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
    except Exception as e:
        ok, msg = False, "%s: %s" % (type(e).__name__, e)
    finally:
        os.remove(path)
    return ("pc task: " + (ok_line or "'%s' installed" % name)) if ok else "pc task NOT installed: %s" % msg[-200:]


if __name__ == "__main__":
    print(__doc__)
