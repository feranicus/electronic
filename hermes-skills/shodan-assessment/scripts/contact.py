"""contact.py - what we open at the company itself, in one place and under one name.

A normal run reads stored data of others. It also opens a few public pages of the company, reads the certificate of its
website and looks up names in public DNS. That is light and lawful, and it is not "nothing": each such request is written
into the log with the time, the host and the reason (run_log.py shows them under WHAT WE OPENED), and all carry this name.
"""
import sys
import time

NAME = "Herkos-Assessment/1.0 (+https://herkos.net)"


def opened(host, why):
    print("CONTACT: %s UTC  %s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), str(host)[:120], why), file=sys.stderr, flush=True)
