# Meshtastic Mesh Monitor

A comprehensive monitoring system for Meshtastic mesh networks that provides RSS feed monitoring, web scraping, AI-powered responses, weather alerts, and situational reporting capabilities.

## Features

- 🌐 **RSS Feed Monitoring**: Automatically monitor RSS feeds and relay updates to the mesh
- 📄 **Web Scraping**: Monitor websites for changes and new content
- 🤖 **AI Integration**: Generate intelligent responses using Google Gemini AI
- 🌦️ **Weather Alerts**: Monitor and relay weather alerts from weather.gov
- 📊 **Situational Reports**: Generate and track network status reports
- 👍 **Message Reactions**: Visual feedback with emoji reactions
- 🔧 **Flexible Configuration**: File-based configuration with automatic loading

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

2. **Create configuration** (see [Configuration](#configuration) section):
   ```bash
   cp config.json.example config.json
   # Edit config.json with your feeds and settings
   ```

3. **Build and run**:
   ```bash
   # Quick deployment script
   ./build_and_deploy.sh
   
   # Or manually:
   docker build -t meshtastic_mesh_monitor .
   docker run -d --name meshtastic_mesh_monitor \
     -v $(pwd)/config.json:/config.json \
     -v $(pwd)/data:/data \
     meshtastic_mesh_monitor
   ```

## Configuration

The monitor uses automatic configuration loading - simply create a `config.json` file and the interfaces load it automatically.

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
restarts or the connection drops.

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

If meshtasticd is installed natively (`apt install meshtasticd`) instead of in Docker,
copy the presets into `/etc/meshtasticd/config.d/` and remove the `meshtasticd` service
from the compose file; MeshMonitor still finds it on `127.0.0.1:4403`.

### RSS Feeds and Web Scrapers

Create a `config.json` file in the project root:

```json
{
  "rss_feeds": [
    {
      "id": "tech_news",
      "name": "Tech News",
      "url": "https://feeds.feedburner.com/TechCrunch",
      "enabled": true,
      "check_interval_hours": 2
    }
  ],
  "web_scrapers": [
    {
      "id": "local_government",
      "name": "City Website",
      "url": "https://www.example.gov/news",
      "enabled": true,
      "check_interval_hours": 24,
      "extractor_type": "links"
    }
  ]
}
```

### Configuration Properties

**RSS Feeds:**
- `id`: Unique identifier (required)
- `name`: Human-readable name (optional)
- `url`: RSS feed URL (required)
- `enabled`: Enable/disable monitoring (default: true)
- `check_interval_hours`: Check frequency in hours (default: 1)

**Web Scrapers:**
- `id`: Unique identifier (required)
- `name`: Human-readable name (optional)
- `url`: Website URL to scrape (required)
- `enabled`: Enable/disable monitoring (default: true)
- `check_interval_hours`: Check frequency in hours (default: 1)
- `extractor_type`: Content extraction method (`generic`, `links`, `twinsburg_links`)
- `css_selector`: CSS selector for targeted content (optional)

### Automatic Loading

The system automatically loads configuration:

```python
# No manual setup required - config loads automatically
rss_interface = RSSInterface()
web_scraper = WebScraperInterface()
```

### Backward Compatibility

Environment variables are still supported for RSS feeds:

```bash
export RSS_FEED_NEWS="https://example.com/news.rss"
export RSS_FEED_TECH="https://techsite.com/feed.xml"
```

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

# Legacy RSS feeds (optional)
RSS_FEED_NEWS=https://example.com/rss.xml
```

### Volume Mounts

```bash
docker run -d \
  -v $(pwd)/config.json:/config.json \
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
else (command replies, announcements, weather alerts, RSS and web items) goes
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
boundaries into numbered packets of at most 200 bytes.

| Variable | Default | Meaning |
|---|---|---|
| `BOT_ADMIN_NODES` | none | Comma separated admin node IDs (`!a1b2c3d4` or decimal) |
| `BOT_COOLDOWN_SECONDS` | `30` | Minimum time between replies to one node |
| `BOT_DISABLED_COMMANDS` | none | Commands to turn off, e.g. `ping` if MeshMonitor answers it |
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
with the day's count; close the issue once it's fixed.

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

### RSS Feed Monitoring
- Automatic detection of new RSS items
- Configurable check intervals per feed
- Rich message formatting with titles, links, and descriptions

### Web Scraping
- Monitor websites for new content and changes
- Extract links, PDFs, and text content
- Support for custom extractors
- Automatic PDF download and processing

### Weather Alerts
- Integration with weather.gov API
- Automatic alert monitoring and relay
- Geographical filtering for relevant alerts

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
- RSS feed check results
- Web scraper activity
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

- **RSS feeds**: Add new feeds to `config.json`
- **Web scrapers**: Create custom extractors in `web_scraper_interface.py`
- **AI responses**: Customize prompts in `gemini_interface.py`
- **Monitoring**: Add new data sources following existing patterns

### Testing Configuration

Use the example script to test your configuration:

```bash
python example_config_usage.py
```

## Troubleshooting

### Common Issues

1. **Configuration not loading**
   - Verify `config.json` is in the project root
   - Check JSON syntax is valid
   - Review logs for error messages

2. **Feeds not updating**
   - Check `enabled` flag is set to `true`
   - Verify `check_interval_hours` setting
   - Ensure feed URLs are accessible

3. **Connection issues**
   - `Nothing listening on localhost:4404`: MeshMonitor is not running, or its Virtual Node
     is off (Dashboard -> Edit Source -> Virtual Node)
   - MeshMonitor can't reach the radio: check `docker logs meshtasticd` (a wrong HAT preset
     or SPI not enabled are the usual causes)
   - Something else (CLI, web client) connected straight to 4403 takes meshtasticd's single
     TCP API slot away from MeshMonitor
   - Verify `MESHTASTIC_HOST` / `MESHTASTIC_PORT`, or `SERIAL_PORT` for a USB radio

4. **AI responses not working**
   - Verify `GEMINI_API_KEY` is set correctly
   - Check API quota and billing status
   - Review logs for API error messages

### Log Analysis

Key log messages to monitor:
- `RSS Interface initialized with X feeds`
- `Web Scraper Interface initialized with X websites`
- `Configuration loaded successfully`
- `New RSS Item Detected` / `Update Detected`

## Build and Deployment

The `build_and_deploy.sh` script automates deployment:

```bash
./build_and_deploy.sh
```

This script:
1. Builds the Docker image
2. Stops any existing container
3. Starts a new container with updated code
4. Follows logs for monitoring

## Contributing

Contributions are welcome! Areas for improvement:

- Additional RSS feed sources
- New web scraper extractors
- Enhanced AI response capabilities
- Mobile-friendly interfaces
- Performance optimizations

Please open an issue or submit a pull request.

## License

This project is licensed under the MIT License.