# Meshtastic Mesh Monitor

A monitoring bot for Meshtastic mesh networks: weather and local news broadcasts, AI replies to direct messages, and situational reports.

## Features

- 📰 **Local News**: New items from the news MCP server (murphy360/news-mcp), relayed to the mesh
- 🤖 **AI Integration**: Generate intelligent responses using Google Gemini AI
- 🌦️ **Weather**: Forecasts and NWS alerts from the weather MCP server (murphy360/weather-mcp)
- 📊 **Situational Reports**: Generate and track network status reports
- 👍 **Message Reactions**: Visual feedback with emoji reactions

## Quick Start

### Docker Installation (Raspberry Pi 4 64bit)

```bash
# Install Docker
curl -sSL https://get.docker.com | sh
sudo usermod -aG docker $USER
sudo systemctl enable docker
```

### Running the Monitor

1. **Clone the repository**:
   ```bash
   git clone https://github.com/murphy360/meshtastic_mesh_monitor.git
   cd meshtastic_mesh_monitor
   ```

2. **Set the environment** (see [Configuration](#configuration)): the connection, and optionally the Gemini
   key and the weather and news servers. `docker-compose-example.yaml` lists them all.

3. **Build and run**:
   ```bash
   # Quick deployment script
   ./build_and_deploy_image.sh
   
   # Or manually:
   docker build -t meshtastic_mesh_monitor .
   docker run -d --name meshtastic_mesh_monitor \
        -v $(pwd)/data:/data \
     meshtastic_mesh_monitor
   ```

## Configuration

Everything is set by environment variables. There is no configuration file.

### Connection Configuration

The radio is a LoRa HAT driven by **meshtasticd**, the Linux-native Meshtastic daemon.
meshtasticd serves one TCP API client at a time, so **MeshMonitor** (map, dashboard,
packet log) holds that connection and re-serves the same API on its **Virtual Node**
port. The monitor connects to the Virtual Node, as do phone apps:

```
LoRa HAT -> meshtasticd :4403 -> MeshMonitor :3001 (web UI)
                                     Virtual Node :4404 <- mesh-monitor, phone apps
```

```bash
# Environment Variables
export CONNECTION_TYPE="tcp"          # tcp (default) or serial
export MESHTASTIC_HOST="localhost"    # Virtual Node host (TCP_SERVER still works as a fallback)
export MESHTASTIC_PORT="4404"         # 4404 = MeshMonitor Virtual Node, 4403 = meshtasticd directly
export SERIAL_PORT="/dev/ttyUSB0"     # only for CONNECTION_TYPE=serial (USB radio)
```

The Virtual Node drops admin packets from its clients unless **Allow admin commands**
is turned on for the source, so the monitor can't change radio settings through it.
Set radio settings in MeshMonitor, or with the Meshtastic CLI against port 4403.

The monitor reconnects on its own, with backoff, if MeshMonitor or meshtasticd
restarts or the connection drops. A drop is a warning in the daily log review. If the
monitor can't connect for 15 minutes, that is an error.

### Raspberry Pi + LoRa HAT

1. **Enable SPI** (and I2C if your HAT has a display or sensors), then reboot:
   ```bash
   sudo raspi-config nonint set_config_var dtparam=spi on /boot/firmware/config.txt
   sudo raspi-config nonint set_config_var dtparam=i2c_arm on /boot/firmware/config.txt
   echo "dtoverlay=spi0-0cs" | sudo tee -a /boot/firmware/config.txt
   sudo reboot
   ```
2. **Pick the preset for your HAT.** The meshtasticd image ships one per supported HAT,
   for example `lora-waveshare-sxxx.yaml` (Waveshare SX126x), `lora-MeshAdv-900M30S.yaml`,
   `lora-MeshAdv-Mini-900M22S.yaml`, `lora-hat-rak-6421-pi-hat.yaml` (RAK WisMesh Pi HAT),
   `lora-Adafruit-RFM9x.yaml` and the Nebra/Zebra HATs:
   ```bash
   docker run --rm meshtastic/meshtasticd:beta-debian ls /etc/meshtasticd/available.d
   docker run --rm meshtastic/meshtasticd:beta-debian \
       cat /etc/meshtasticd/available.d/<your-hat>.yaml > meshtasticd/config.d/lora.yaml
   ```
3. **Start the stack** (meshtasticd, MeshMonitor and the monitor):
   ```bash
   cp docker-compose-example.yaml docker-compose.yaml   # set GEMINI_API_KEY and MeshMonitor's secrets
   docker build -t meshtastic_mesh_monitor .
   docker compose up -d
   ```
4. **Set the region** once (a new meshtasticd node has none and will not transmit),
   in MeshMonitor's device settings at `http://<pi>:3001`, or with the Meshtastic CLI
   after stopping MeshMonitor (`docker compose stop meshmonitor`), since meshtasticd
   takes one TCP client at a time:
   ```bash
   meshtastic --host localhost --set lora.region US
   ```

Example: the Waveshare SX1262 LoRa/GNSS HAT uses `lora-waveshare-sxxx.yaml`, plus
`gps-ttyS0.yaml` for its GPS (enable the UART with `sudo raspi-config nonint do_serial_hw 0`
and disable the serial console with `sudo raspi-config nonint do_serial_cons 1`).

**The Waveshare SX1262 HAT can lose long messages.** Meshtastic
[does not recommend it](https://meshtastic.org/docs/meshtasticd/hardware/) for that reason. If short messages from the
bot arrive and long ones don't, lower `MESSAGE_MAX_BYTES`. The bot then sends more, shorter packets. That uses more
airtime, and it does not help messages typed in MeshMonitor. The lasting fix is another radio.

If meshtasticd is installed natively (`apt install meshtasticd`) instead of in Docker,
copy the presets into `/etc/meshtasticd/config.d/` and remove the `meshtasticd` service
from the compose file; MeshMonitor still finds it on `127.0.0.1:4403`.

### Weather and Local News

The bot does not fetch weather or news itself. It asks two MCP servers, which run on another machine
(Don't Panic in this setup):

- **murphy360/weather-mcp** for forecasts and NWS alerts.
- **murphy360/news-mcp** for local news. Its list of feeds and pages is its own setting, Twinsburg's by default.

Each is off until both its URL and its key are set. The key is one of that server's `MCP_API_KEYS`: make one with
`key=$(openssl rand -hex 32); echo "$key"; printf %s "$key" | sha256sum`, give the server `mesh-bot:<hash>` and
the bot the key.

| Setting              | What it does                                                                          |
| -------------------- | ------------------------------------------------------------------------------------- |
| `WEATHER_MCP_URL`    | The weather server's MCP endpoint, e.g. `https://dontpanic.ddns.net/mcp/weather`.      |
| `WEATHER_MCP_KEY`    | The bot's key for it.                                                                 |
| `NEWS_MCP_URL`       | The news server's MCP endpoint, e.g. `https://dontpanic.ddns.net/mcp/news`.            |
| `NEWS_MCP_KEY`       | The bot's key for it.                                                                 |
| `NEWS_TOPICS`        | Optional. Only these topics, comma separated, e.g. `news,alerts,events`. Default: all. |
| `NEWS_CHECK_MINUTES` | Optional. Minutes between news checks (15).                                           |

What the bot sends, all on the admin channel:

- **Forecast**: one line every 6 hours for the bot's own node, and on the `forecast` command for the asker's node.
  A 6-hour forecast that fails is tried again every 10 minutes until it is sent.
- **Alerts**: checked every minute. A new or updated NWS alert is sent word for word; an alert that goes away
  gets an "ended" line with the time it was issued and its headline. A message the radio did not take is sent again
  the next minute. When no other node is heard relaying an alert, the radio repeats it, three times in total at most.
  A check that fails is logged as a warning and tried again the next minute. After five
  failed checks in a row it is logged as an error, so the daily log review files it.
- **News**: every check, each item the news server first saw since the last check, with its link. Items that were
  already there when the server first read a source are old news and are never sent. A check that fails loses
  nothing: the next one covers the same time.

**Node status**: some nodes send a short status text that their owner sets. The bot keeps the latest one for each node.
The admin channel hears about a status when it is new, changed or cleared, not each time the node repeats it. Send
`nodestatus <node>` to see it again.

## Docker Configuration

### Environment Variables

```bash
# Connection settings
CONNECTION_TYPE=tcp
MESHTASTIC_HOST=localhost
MESHTASTIC_PORT=4404   # MeshMonitor Virtual Node
SERIAL_PORT=/dev/ttyUSB0   # only for CONNECTION_TYPE=serial

# AI Integration (optional)
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite

# Bot (optional, see "Bot and Autoresponder")
BOT_ADMIN_NODES=!a1b2c3d4
BOT_COOLDOWN_SECONDS=30
BOT_DISABLED_COMMANDS=

# Weather and local news (optional, see "Weather and Local News")
WEATHER_MCP_URL=https://dontpanic.ddns.net/mcp/weather
WEATHER_MCP_KEY=your_key
NEWS_MCP_URL=https://dontpanic.ddns.net/mcp/news
NEWS_MCP_KEY=your_key
```

### Volume Mounts

```bash
docker run -d \
  -v $(pwd)/data:/data \
  --network host \
  -e MESHTASTIC_HOST=localhost \
  --name mesh_monitor \
  meshtastic_mesh_monitor
```

## Bot and Autoresponder

The bot answers commands on any channel and by DM, and chats with Gemini when a
node DMs it something that isn't a command. Channel chatter that isn't a command
is ignored.

A message is a command only when it **starts** with the command, so "can you
trace node abc?" does nothing while "trace node abc" or "!tracenode abc" runs.
Gemini is used for one thing: replying to DMs that aren't commands. Everything
else (command replies, announcements, weather alerts, news items) goes
out as plain text, so names, numbers and links are never reworded. The bot's
name in those replies comes from its own node, so renaming the node renames the
bot (checked every minute; open conversations start over).

| Command | Who | What it does |
|---|---|---|
| `help` | anyone | Lists the commands you can use |
| `ping` | anyone | Pong with the monitor's town and your distance |
| `sitrep` | anyone | Mesh status report |
| `forecast` (`get forecast`) | anyone | NWS forecast at your node (or the monitor's) |
| `setnoi` / `removenoi <node>` | admin | Mark or unmark a node of interest |
| `removenode <node>` | admin | Remove a node from the database and the radio's node list |
| `requesttelemetry <node>` | admin | Ask a node for device metrics |
| `tracenode <node>` | admin | Traceroute (one every 30s) |
| `setaircraft` / `removeaircraft <node>` | admin | Mark or unmark a node as an aircraft |
| `nodestatus <node>` | admin | The latest status text a node sent, and when |
| `sendnodeinfo` | admin | Broadcast the monitor's node info |
| `sendposition <node>` | admin | Send the monitor's position to a node |

`<node>` is a short name, long name, `!id` or node number. Multi-word forms such
as `trace node` and `set node of interest` still work.

**Admins** are anyone on the admin channel (channel 1), plus the nodes listed in
`BOT_ADMIN_NODES`, who can also run admin commands from the public channel or by
DM. Anyone else who tries one by DM is told it is admin only; on a channel it is
ignored.

**Flood control**: each node gets at most one reply per `BOT_COOLDOWN_SECONDS`
(default 30). Admins are not throttled. Long replies are split on word
boundaries into numbered packets of at most `MESSAGE_MAX_BYTES`. The radio sends a
numbered packet again when it hears no other node relay it, three times in total at most.
Parts go out 10 seconds apart, so a long reply takes up to a minute or so to arrive.

| Variable | Default | Meaning |
|---|---|---|
| `BOT_ADMIN_NODES` | none | Comma separated admin node IDs (`!a1b2c3d4` or decimal) |
| `BOT_COOLDOWN_SECONDS` | `30` | Minimum time between replies to one node |
| `BOT_DISABLED_COMMANDS` | none | Commands to turn off, e.g. `ping` if MeshMonitor answers it |
| `MESSAGE_MAX_BYTES` | `200` | Longest packet the bot sends, 40 to 200 bytes. Lower it when long messages go missing |
| `GEMINI_API_KEY` | none | [Google AI Studio](https://aistudio.google.com/) key. Without it the bot still runs; DMs get a fixed reply and messages go out as written |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model. Change it here when Google [retires a model](https://ai.google.dev/gemini-api/docs/deprecations) |
| `GEMINI_MAX_OUTPUT_TOKENS` | `256` | Token cap per reply |
| `GEMINI_MAX_PRIVATE_CHATS` | `20` | DM conversations kept in memory |
| `GEMINI_MAX_CHAT_TURNS` | `20` | Turns per conversation before it starts over |
| `LOG_REVIEW_HOUR_UTC` | `13` | When the daily log review runs (13 UTC is 8 AM Eastern in winter, 9 AM in summer) |
| `LOG_REVIEW_DIR` | `/data` | Where the daily review files go |

**Daily log review**: the bot counts every warning and error it logs, grouped
so a repeated problem is one line. Once a day it writes
`/data/log_review_YYYY-MM-DD.txt` (each problem, how often, and an example)
and sends a one-line summary to the admin channel.

With `LOG_REVIEW_GITHUB_TOKEN` set (a fine-grained token with Issues read and
write on this repository), each kind of error also becomes a GitHub issue
labelled `log-review`. An error that already has an open issue gets a comment
with the day's count; close the issue once it's fixed. When reading a
packet fails, the issue names the function and line that failed. Coordinates in the
example are blanked in the issue, because it can be public. The review file in
`/data` keeps them.

### Running behind MeshMonitor

[MeshMonitor](https://github.com/Yeraze/meshmonitor) owns the connection to
meshtasticd and offers a **virtual node**: a Meshtastic TCP endpoint that other
clients can share. Point the bot at it instead of meshtasticd:

```bash
MESHTASTIC_HOST=localhost   # the MeshMonitor host
MESHTASTIC_PORT=4404        # MeshMonitor's virtual node port
```

- Enable the virtual node in MeshMonitor's settings and check its port there.
- MeshMonitor can block admin messages from virtual node clients. `removenode`
  needs them; the other commands do not.
- If MeshMonitor's own autoresponder answers `ping`, set
  `BOT_DISABLED_COMMANDS=ping` so the mesh doesn't get two replies.
- Never point the bot at meshtasticd's port 4403 while MeshMonitor is running:
  meshtasticd serves one TCP client, so one of them would lose the radio.

`docker-compose-example.yaml` runs the whole stack with these settings.

## Monitoring Features

### Local News
- New items from the news MCP server, sent once each with their link
- Topics and check interval set by environment variables

### Weather Alerts
- NWS alerts from the weather MCP server, for the bot's own position
- Sent word for word when new or updated, with a line that names the alert when it ends

### Network Monitoring
- Track node status and connectivity
- Generate situational reports (SITREP)
- Monitor mesh health and performance

## Logging and Monitoring

View logs in real-time:

```bash
# Follow logs
docker logs -f meshtastic_mesh_monitor

# View recent logs
docker logs --tail 100 meshtastic_mesh_monitor
```

Logs include:
- Weather and news checks
- AI response generation
- Network events and status
- Configuration loading status

## Development

### Running Locally

```bash
# Install dependencies
pip install -r requirements.txt

# Run the monitor
python src/mesh-monitor.py
```

### Adding New Features

The monitor is designed for extensibility:

- **News sources**: set them on the news server (murphy360/news-mcp, `NEWS_SOURCES_FILE`)
- **AI responses**: Customize prompts in `gemini_interface.py`
- **Monitoring**: Add new data sources following existing patterns

## Troubleshooting

### Common Issues

1. **No weather or news**
   - Check that `WEATHER_MCP_URL` and `WEATHER_MCP_KEY` (or the `NEWS_` pair) are both set
   - `answered 401`: the key is not in that server's `MCP_API_KEYS`
   - Ask the news server's `news_sources` tool which sources fail

2. **Connection issues**
   - `Nothing listening on localhost:4404`: MeshMonitor is not running, or its Virtual Node
     is off (Dashboard -> Edit Source -> Virtual Node)
   - MeshMonitor can't reach the radio: check `docker logs meshtasticd` (a wrong HAT preset
     or SPI not enabled are the usual causes)
   - Something else (CLI, web client) connected straight to 4403 takes meshtasticd's single
     TCP API slot away from MeshMonitor
   - Verify `MESHTASTIC_HOST` / `MESHTASTIC_PORT`, or `SERIAL_PORT` for a USB radio

3. **AI responses not working**
   - Verify `GEMINI_API_KEY` is set correctly
   - Check API quota and billing status
   - Review logs for API error messages

### Log Analysis

Key log messages to monitor:
- `Unhandled Portnum`: a node sent a Meshtastic packet type the bot has no handler for. Nothing is broken. Every such
  packet is logged, and the admin channel gets one message a day for each packet type from each node.
- `Weather forecast not sent (N tries in a row)` / `News check failed, will retry`: the weather or news server did not
  answer. A warning at first, and an error from the third failure in a row.
- `WEATHER_MCP_URL or WEATHER_MCP_KEY is not set: weather is off` (and the same for news)
- `Error checking for weather alerts (N checks in a row)` / `Error checking the news`
- `Weather alert check failed, will retry` is a warning: NWS or the network failed once, and the next check retries
- `Place name lookup failed`: OpenStreetMap's Nominatim service did not answer, or refused because of too many
  lookups (status 429, or 629 from a fault on their side). The bot waits a minute before the next lookup, and up to
  an hour if it keeps failing. Until then a new position shows no town. Names already looked up are remembered until
  the bot restarts. A warning at first, and an error from the fifth failure in a row.
- `Packet from <number>, which has sent no NodeInfo yet: ignored` is normal: the radio heard a node it does not
  know yet, often an encrypted packet from a stranger

## Build and Deployment

The `build_and_deploy_image.sh` script automates deployment:

```bash
./build_and_deploy_image.sh
```

This script:
1. Builds the Docker image
2. Stops any existing container
3. Starts a new container with updated code
4. Follows logs for monitoring

## Contributing

Contributions are welcome! Areas for improvement:

- Enhanced AI response capabilities
- Mobile-friendly interfaces
- Performance optimizations

Please open an issue or submit a pull request.

## License

This project is licensed under the MIT License.