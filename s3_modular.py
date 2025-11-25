import requests
import boto3
import os
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from botocore.exceptions import ClientError
from bossenv import load_aws_secrets
import hashlib
from typing import Optional

app = FastAPI()

# Load AWS credentials
load_aws_secrets()
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
BUCKET_NAME = "profile-image-cache-storage"

class ImageRequest(BaseModel):
    url: str

class ImageResponse(BaseModel):
    s3_url: str
    cached: bool

def download_linkedin_image(url, save_path="linkedin_image.jpg"):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }

    response = requests.get(url, headers=headers)

    if response.status_code == 200:
        with open(save_path, "wb") as f:
            f.write(response.content)
        print(f"Image downloaded successfully to {save_path}")
        return True
    else:
        print(f"Failed to download image: {response.status_code}")
        return False

def upload_to_s3(file_path, bucket_name, s3_key=None, remove_local=False):
    """Upload a file to an S3 bucket"""
    if s3_key is None:
        s3_key = os.path.basename(file_path)
    
    # Create S3 client with explicit credentials
    s3_client = boto3.client(
        's3',
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY
    )
    
    try:
        # Upload the file
        s3_client.upload_file(file_path, bucket_name, s3_key)
        print(f"Successfully uploaded {file_path} to {bucket_name}/{s3_key}")
        
        # Remove local file if specified
        if remove_local:
            os.remove(file_path)
            print(f"Removed local file: {file_path}")
            
        return True
    
    except ClientError as e:
        print(f"Error uploading file to S3: {e}")
        return False

def check_image_exists(s3_key, bucket_name):
    """Check if an image already exists in S3"""
    s3_client = boto3.client(
        's3',
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY
    )
    
    try:
        s3_client.head_object(Bucket=bucket_name, Key=s3_key)
        return True
    except ClientError as e:
        # If the object does not exist, a 404 error is returned
        if e.response['Error']['Code'] == '404':
            return False
        else:
            raise

def get_s3_url(bucket_name, s3_key):
    """Generate the S3 URL for the image"""
    return f"https://{bucket_name}.s3.amazonaws.com/{s3_key}"

@app.post("/linkedin-image", response_model=ImageResponse)
async def process_linkedin_image(request: ImageRequest):
    # Generate a unique key based on the URL
    url_hash = hashlib.md5(request.url.encode()).hexdigest()
    s3_key = f"profile_images/{url_hash}.jpg"
    
    # Check if image already exists in S3
    if check_image_exists(s3_key, BUCKET_NAME):
        # Return existing S3 URL if image is already cached
        return ImageResponse(
            s3_url=get_s3_url(BUCKET_NAME, s3_key),
            cached=True
        )
    
    # Download image if not cached
    local_file = f"temp_{url_hash}.jpg"
    if download_linkedin_image(request.url, local_file):
        # Upload to S3
        if upload_to_s3(local_file, BUCKET_NAME, s3_key, remove_local=True):
            return ImageResponse(
                s3_url=get_s3_url(BUCKET_NAME, s3_key),
                cached=False
            )
        else:
            raise HTTPException(status_code=500, detail="Failed to upload image to S3")
    else:
        raise HTTPException(status_code=400, detail="Failed to download image from LinkedIn")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)