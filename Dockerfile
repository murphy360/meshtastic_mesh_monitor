FROM ubuntu:26.04

# Install dependencies and required Python packages
RUN apt-get update && apt-get install -y \
    python3 \
    python3-venv \
    sqlite3 \
    vim

# Copy requirements.txt before installing Python packages
COPY requirements.txt /app/requirements.txt

# Ubuntu 26.04 marks the system Python as externally managed (PEP 668), so
# packages go in a virtual environment rather than a system-wide pip install.
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy only files in src directory to /app
COPY src/ /app

# Set the working directory
WORKDIR /app

# Run mesh-monitor.py on startup
CMD ["python3", "mesh-monitor.py"]
