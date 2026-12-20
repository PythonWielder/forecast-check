"""Where the jobs keep files: S3 in production, a folder in tests and on a PC."""
import gzip
import json
from pathlib import Path


class S3Store:
    def __init__(self, raw_bucket, data_bucket):
        import boto3
        self.s3, self.raw, self.data = boto3.client("s3"), raw_bucket, data_bucket

    def read_json(self, key):
        try:
            return json.loads(self.s3.get_object(Bucket=self.data, Key=key)["Body"].read())
        except self.s3.exceptions.NoSuchKey:
            return None

    def write_json(self, key, value):
        self.s3.put_object(
            Bucket=self.data, Key=key, Body=json.dumps(value, separators=(",", ":")).encode(),
            ContentType="application/json", CacheControl="public, max-age=60, s-maxage=300",
        )

    def write_raw(self, key, text):
        self.s3.put_object(Bucket=self.raw, Key=key, Body=gzip.compress(text.encode(), mtime=0), ContentType="application/gzip")


class FolderStore:
    def __init__(self, folder):
        self.folder = Path(folder)

    def read_json(self, key):
        path = self.folder / key
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def write_json(self, key, value):
        path = self.folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def write_raw(self, key, text):
        path = self.folder / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(text.encode(), mtime=0))
