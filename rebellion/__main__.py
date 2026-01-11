"""Main CLI application for downloading 2000AD comics."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Optional, List, Set
import requests
from tqdm import tqdm

from .client import Client, Product


def md5_hex(s: str) -> str:
    """Generate MD5 hex digest of a string.
    
    Args:
        s: String to hash
        
    Returns:
        MD5 hex digest
    """
    md5 = hashlib.md5()
    md5.update(s.encode('utf-8'))
    return md5.hexdigest()


def list_entitlements(client: Client) -> None:
    """List available product entitlements.
    
    Args:
        client: Authenticated client
    """
    entitlements = client.get_entitlements()
    for code in entitlements:
        print(code)


def download_comics(
    client: Client,
    path: Path,
    format_type: str,
    product: Optional[str] = None
) -> None:
    """Download comics.
    
    Args:
        client: Authenticated client
        path: Download path
        format_type: Format to download (pdf or cbz)
        product: Optional specific product to download
    """
    # Ensure download path exists
    path.mkdir(parents=True, exist_ok=True)
    
    manifest_path = path / ".manifest.json"
    
    # Load existing manifest
    manifest: List[dict] = []
    if manifest_path.exists():
        with open(manifest_path, 'r') as f:
            manifest = json.load(f)
    
    # Create index of already downloaded products
    index: Set[str] = {prod["product_code"] for prod in manifest}
    
    # Determine what to download
    if product:
        # Remove from manifest if re-downloading
        if product in index:
            manifest = [p for p in manifest if p["product_code"].lower() != product.lower()]
        to_download = client.get_products([product])
    else:
        # Get all entitlements
        entitlements = client.get_entitlements()
        
        # Filter out already downloaded
        to_fetch = [code for code in entitlements if code not in index]
        
        if not to_fetch:
            print("No new products available")
            return
        
        print("Downloading product details...")
        
        # Fetch product details in chunks
        to_download = []
        with tqdm(total=len(to_fetch), desc="Fetching products") as pbar:
            for i in range(0, len(to_fetch), 5):
                chunk = to_fetch[i:i+5]
                products = client.get_products(chunk)
                to_download.extend(products)
                pbar.update(len(chunk))
    
    if not to_download:
        return
    
    # Download each product
    suffix = format_type.lower()
    
    for product_obj in to_download:
        for medium in product_obj.media:
            if medium.content_type.endswith(suffix):
                # Request download URL
                download_url = client.request_medium(medium.id)
                
                # Download file
                download_path = path / medium.file_name
                print(f"Downloading {product_obj.product_code} to {download_path}")
                
                response = requests.get(download_url, stream=True)
                response.raise_for_status()
                
                total_size = medium.file_size
                
                with open(download_path, 'wb') as f:
                    with tqdm(total=total_size, unit='B', unit_scale=True, desc=medium.file_name) as pbar:
                        for chunk in response.iter_content(chunk_size=16384):
                            if chunk:
                                f.write(chunk)
                                pbar.update(len(chunk))
        
        # Add to manifest
        manifest.append({
            "id": product_obj.id,
            "product_code": product_obj.product_code,
            "name": product_obj.name,
            "media": [
                {
                    "id": m.id,
                    "content_type": m.content_type,
                    "file_name": m.file_name,
                    "md5": m.md5,
                    "file_size": m.file_size
                }
                for m in product_obj.media
            ]
        })
        
        # Save manifest after each product
        with open(manifest_path, 'w') as f:
            json.dump(manifest, f, indent=2)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        prog="rebellion",
        description="A tool to download 2000AD comics"
    )
    
    parser.add_argument(
        "--email",
        help="Email address (or set REBELLION_EMAIL env var)",
        default=os.environ.get("REBELLION_EMAIL")
    )
    
    parser.add_argument(
        "--password",
        help="Password (or set REBELLION_PASSWORD env var)",
        default=os.environ.get("REBELLION_PASSWORD")
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # List command
    subparsers.add_parser("list", help="Lists the available products")
    
    # Download command
    download_parser = subparsers.add_parser("download", help="Download comics")
    download_parser.add_argument(
        "--path",
        required=True,
        type=Path,
        help="Path to place downloads"
    )
    download_parser.add_argument(
        "--format",
        choices=["pdf", "cbz"],
        default="pdf",
        help="The format to download (default: pdf)"
    )
    download_parser.add_argument(
        "--product",
        help="The individual product to download (otherwise all available)"
    )
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Check that email and password are provided
    if not args.email or not args.password:
        print("Error: --email and --password are required (or set REBELLION_EMAIL and REBELLION_PASSWORD)", file=sys.stderr)
        sys.exit(1)
    
    # Create client
    client_id = md5_hex(args.email)
    client = Client(client_id)
    
    # Login
    try:
        client.login(args.email, args.password)
    except Exception as e:
        print(f"Login failed: {e}", file=sys.stderr)
        sys.exit(1)
    
    # Execute command
    try:
        if args.command == "list":
            list_entitlements(client)
        elif args.command == "download":
            download_comics(client, args.path, args.format, args.product)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
