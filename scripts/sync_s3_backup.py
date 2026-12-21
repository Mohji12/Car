"""Download all objects from S3, preserving bucket key paths (prefix folders)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / "artifacts" / "api-python" / ".env"
OUT_BASE = ROOT / "backups" / "s3"


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def main() -> None:
    cfg = load_env(ENV_PATH)
    access_key = cfg.get("AWS_ACCESS_KEY_ID")
    secret_key = cfg.get("AWS_SECRET_ACCESS_KEY")
    bucket = cfg.get("S3_BUCKET")
    region = cfg.get("AWS_REGION") or "us-east-1"

    if not access_key or not secret_key or not bucket:
        raise SystemExit("AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, and S3_BUCKET must be set in .env")

    out_dir = OUT_BASE / bucket
    out_dir.mkdir(parents=True, exist_ok=True)

    client = boto3.client(
        "s3",
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
    )

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    manifest_path = out_dir / f"_sync_manifest_{stamp}.txt"

    downloaded = 0
    skipped = 0
    errors: list[str] = []

    paginator = client.get_paginator("list_objects_v2")
    with manifest_path.open("w", encoding="utf-8") as manifest:
        manifest.write(f"# S3 sync from s3://{bucket}/\n")
        manifest.write(f"# Started: {dt.datetime.now(dt.timezone.utc).isoformat()}\n\n")

        for page in paginator.paginate(Bucket=bucket):
            for obj in page.get("Contents") or []:
                key = obj["Key"]
                if key.endswith("/"):
                    continue

                dest = out_dir.joinpath(*key.split("/"))
                dest.parent.mkdir(parents=True, exist_ok=True)

                try:
                    if dest.is_file() and dest.stat().st_size == obj.get("Size", -1):
                        skipped += 1
                        manifest.write(f"SKIP\t{key}\n")
                        continue
                    client.download_file(bucket, key, str(dest))
                    downloaded += 1
                    manifest.write(f"OK\t{key}\n")
                except ClientError as exc:
                    msg = f"FAIL\t{key}\t{exc}"
                    errors.append(msg)
                    manifest.write(msg + "\n")

        manifest.write(f"\n# downloaded={downloaded} skipped={skipped} errors={len(errors)}\n")

    print(f"Bucket: s3://{bucket}/")
    print(f"Output: {out_dir}")
    print(f"Downloaded: {downloaded}, skipped (unchanged size): {skipped}, errors: {len(errors)}")
    print(f"Manifest: {manifest_path}")
    if errors:
        for line in errors[:20]:
            print(line)
        if len(errors) > 20:
            print(f"... and {len(errors) - 20} more errors")
        raise SystemExit(1)


if __name__ == "__main__":
    main()