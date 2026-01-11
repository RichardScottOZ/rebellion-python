# rebellion-python
A Python tool to download 2000AD comics from the Rebellion API.

This is a Python port of the [original Rust version](https://github.com/RichardScottOZ/rebellion).

## Installation

```bash
pip install .
```

For development:

```bash
pip install -e ".[dev]"
```

## Usage

### List Available Comics

```bash
rebellion --email your@email.com --password yourpassword list
```

### Download Comics

Download all available comics in PDF format:

```bash
rebellion --email your@email.com --password yourpassword download --path /path/to/downloads --format pdf
```

Download all available comics in CBZ format:

```bash
rebellion --email your@email.com --password yourpassword download --path /path/to/downloads --format cbz
```

Download a specific product:

```bash
rebellion --email your@email.com --password yourpassword download --path /path/to/downloads --format cbz --product PRODUCT_CODE
```

### Environment Variables

You can set credentials via environment variables:

```bash
export REBELLION_EMAIL=your@email.com
export REBELLION_PASSWORD=yourpassword

rebellion list
rebellion download --path /path/to/downloads --format pdf
```

## Features

- List available comic entitlements
- Download comics in PDF or CBZ format
- Progress tracking during downloads
- Manifest tracking to avoid re-downloading
- Rate limiting and automatic retry with authentication refresh
- Handles the Rebellion ROSACAP protocol

## Requirements

- Python 3.8 or higher
- requests
- tqdm
