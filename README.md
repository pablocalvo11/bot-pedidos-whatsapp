# WhatsApp order bot for a butcher shop

A WhatsApp assistant and order-management panel built for **Carnicas Corella**, a small butcher shop in Spain where most customers place their orders by WhatsApp.

Before: every order arrived as a free-text WhatsApp message, was copied onto paper by hand and carried to the packing area.
Now: the bot understands the message, asks for anything missing, and the order lands in a shared list that the whole office can edit and print in one click.

> 🇪🇸 The full installation and user manual is in Spanish: **[LEEME.md](LEEME.md)**.

![Order list](docs/img/pedidos.png)

## What it does

**For customers (on WhatsApp)**
- Understands orders written naturally, e.g. *"hola soy Charo, para mañana por la mañana 2kg de chuletas y 2 morcillas"*: it extracts the **name**, the **pickup day and time slot** and the **items**, and asks only for what's missing.
- Shows a summary with **Confirm / Change** buttons before saving the order.
- Lets customers **add items**, **change the pickup day** or **cancel** an order by chatting.
- Answers **"is my order ready?" / "how much is it?"** with the status and the final amount.
- Gives the opening hours, warns about closed days and holidays, and tells customers when they'll get a reply if they write after hours.
- Anything that isn't an order (questions, audio, photos) goes to the shop's inbox.
- Shows a privacy notice on first contact and handles "delete my data" requests.

**For the shop (web panel, on 3 office PCs)**
- Order list by pickup day, editable, with **one-click printing**: one ticket per order with a box next to each item to write down the weight.
- **"✔ Ready" button with the amount**: the customer gets *"your order is ready, total: 23,45 €"* so they come with the money ready.
- **Messages** inbox: a WhatsApp-like chat to answer customers from any PC.
- **Windows notifications** for new orders and questions (even with the panel closed), a red badge with the count on the taskbar icon, and alerts if the bot stops working.
- Installable as an app (PWA) with its own icon. Status indicator (🟢 / 🟠 / 🔴) that checks end-to-end that WhatsApp can reach the bot.

| Messages inbox | Printed tickets |
|---|---|
| ![Messages](docs/img/mensajes.png) | ![Tickets](docs/img/ticket.png) |

The built-in WhatsApp simulator lets you test the whole flow without a WhatsApp account:

![Simulator](docs/img/whatsapp.png)

## Design goals

- **Zero running cost.** Uses the official WhatsApp Cloud API and only ever sends free messages (replies within WhatsApp's 24-hour customer-service window). Messages that would be charged are never sent automatically: the customer is told to ask *"¿está listo?"* on pickup day, which reopens the free window. Paid template messages are supported but off by default.
- **No dependencies.** One Python file using only the standard library (`http.server`, `sqlite3`, `urllib`). Nothing to `pip install`.
- **Runs on an office PC.** No server to rent: [ngrok](https://ngrok.com)'s free static domain exposes the webhook; the other PCs use the panel over the local network.
- **Usable by non-technical staff.** Desktop icon, auto-start, Windows toast notifications, one-click install/uninstall scripts, everything in Spanish.

## How it works

```
Customer (WhatsApp) ──► Meta WhatsApp Cloud API ──► ngrok ──► bot.py (main PC)
                                                              ├─ rule-based Spanish parser (name / day / items)
                                                              ├─ conversation state machine
                                                              ├─ SQLite (orders, chats)
                                                              └─ web panel + JSON API ◄── 3 office PCs (PWA)
                                                                                         └─ avisador.ps1 (Windows toasts)
```

- **`bot.py`**: webhook (with signature verification), conversation logic, Spanish date and order parsing, web panel, JSON API, launcher and health checks.
- **`avisador.ps1`**: background notifier on each PC. It polls the API and shows native Windows toasts, including "the main PC is not responding".
- **`instalar.bat` / `desinstalar.bat`**: create or remove the desktop shortcuts, auto-start and the installed app.
- **`config.ejemplo.json`**: example configuration (opening hours, holidays, message texts, WhatsApp credentials). Copied to `config.json` on first run. `config.json` is git-ignored.

## Quick start

```bash
python bot.py          # Windows: py bot.py
```

Then open <http://localhost:8080/simulador> (user `admin`, password from `config.json`) and chat as if you were a customer. Orders appear at <http://localhost:8080/pedidos>.

Connecting the real WhatsApp number (Meta app, token, webhook, ngrok) and installing it on the office PCs is explained step by step in [LEEME.md](LEEME.md).

## Tech

Python 3 (standard library only) · SQLite · WhatsApp Cloud API · HTML/CSS/vanilla JS · PWA (manifest, service worker, Badging API) · PowerShell (Windows toast notifications, installers) · ngrok

## License

© 2026 Pablo ([@pablocalvo11](https://github.com/pablocalvo11)). **All rights reserved.**
This code is published for portfolio viewing only: it may not be used, copied, modified or distributed without written permission. See [LICENSE](LICENSE).
