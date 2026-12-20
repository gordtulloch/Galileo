<!-- order: 29 -->
# Equipment

Equipment is where you tell Galileo what hardware you have: one page for each kind of device. Settings are stored per **Pier** (one mount with its telescope(s) and devices) within an **Observatory**, using the Observatory and Pier selectors in the top bar. Work through the categories in the left menu, setting each up the same way:

1. Choose the **Driver**: Alpaca or INDI.
2. Enter the **Server** (and **Port**) of the machine the driver runs on, and press **Scan** to list the devices it offers.
3. Pick the device in **Device** and press **Connect**.
4. That is all: what you pick is saved for this Pier at once. The Equipment screens have no Save button.

You only need to type a server once per session: the Driver, Server and Port you enter on one page are filled in on every other page that has no saved device, so with all your devices on one INDI or Alpaca server you just press **Scan** on each page. A page with a saved device keeps its own settings, and you can change any filled-in value; nothing is stored for a page until you change one of its fields.

After that, the **Connect** button in the top bar connects every saved device at once, and "Connect on startup" does so when Galileo starts.
