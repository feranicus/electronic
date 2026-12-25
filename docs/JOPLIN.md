# Joplin: your private notes server

It runs on production and only your own devices can reach it, through Tailscale. Nothing of it is on the internet.

## Install or repair

    cd "C:\Python SW\Linkedin Scraper"
    python ship.py --joplin

What happens: the server joins your Tailscale network with the key jobhw.org already uses. Only when that key is used up does your
browser open, once. Then Joplin 3.8.1 starts. As long as there is no note in it, it starts with an empty database; with notes in it
they are backed up, tried on a copy and kept. At the end you choose the e-mail and password for your account.
Running it again is safe. It changes nothing when everything works. After it, the normal ship continues.

Once, in the Tailscale admin (https://console.tailscale.com/admin/machines): `herkos-server`, the three dots, **Disable key
expiry**. Otherwise the server leaves your network after about six months. You get a Telegram message three weeks before.

## Connect a device

1. Tailscale on the device, signed in with your s4biz.io account. The PC has it already.
2. Joplin: Windows from https://joplinapp.org, phone from the app store.
3. Joplin, Settings, Synchronisation: target **Joplin Server**. The address is the one `ship.py --joplin` prints at the end
   (`http://herkos-server....ts.net:22300`), then your e-mail and password. **Check synchronisation configuration**, then OK.

`http` is right here: Tailscale encrypts everything between your devices and the server.

## Move from Evernote

Do this on the PC, in this order. **Do not cancel Evernote before step 5.**

1. **One notebook first.** In Evernote: right click a small notebook, Export, format ENEX. In Joplin: File, Import, ENEX (Markdown).
   Look at tables, pictures and PDFs. If the look of a note matters, import that notebook as ENEX (HTML) instead.
2. **Then all of them.** Evernote exports one notebook at a time. With many notebooks `evernote-backup` does it in one go
   (https://github.com/vzhd1701/evernote-backup, not made by Evernote):

        winget install -e --id vzhd1701.EvernoteBackup
        evernote-backup init-db
        evernote-backup sync
        evernote-backup export C:\Evernote-Export

3. Joplin: File, Import, ENEX (directory), choose that folder. It makes one notebook per file.
4. **Compare the number of notes** per notebook in Evernote and in Joplin. Open a few old notes, a few with attachments.
   Lost on the way: font colours and sizes, and some links between notes. Text in pictures is found again when you switch on OCR.
5. Let it synchronise to the end, look on the phone, wait one night for the backup. Keep `C:\Evernote-Export` as your own copy.
   Then cancel Evernote.

Notebook stacks do not exist in ENEX; put the notebooks under each other in Joplin by hand.
Look at the size of the export first. The server has about 20 GB free for everything. Above 5 GB, say so before you import.

## Every night, 02:50 UTC

Backup, restored and counted, a copy outside the server, does it answer, how long is the Tailscale key valid. You hear only when
something is wrong.

## When it does not work

| What you see | What to do |
|---|---|
| A device cannot reach it | Is Tailscale on and connected on that device? |
| "Invalid origin" | The address must be exactly the printed one |
| Password lost | `python ship.py --joplin` asks for a new one |
| Anything else | `python ship.py --joplin` repairs it or names the reason |

## Why it broke on 25 December 2026

It listened on an address of the Amnezia VPN. That VPN was removed on 20 December, and the address with it, so no device could
reach it any more. On 25 December the security repair recreated the container, and it could not start at all. Now it listens
inside the server only and Tailscale forwards to it. The security repair no longer recreates a container whose address is
gone, reports a service that stands still, and retiring a stack stops when another service uses its address.
