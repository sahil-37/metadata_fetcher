#!/bin/bash

echo "🔬 Starting Article Fetcher..."

# Check if .env exists
if [ ! -f .env ]; then
    echo "⚠️  .env file not found. Creating template..."
    cp .env.template .env
    echo "📝 Please edit .env with your API keys"
    exit 1
fi

# Create necessary directories
mkdir -p data/raw data/processed logs

# Install dependencies if needed
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

source venv/bin/activate
pip install -r requirements.txt

# Start the Flask app
echo "🚀 Starting web interface at http://localhost:8080"
python main.py