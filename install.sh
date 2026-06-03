#!/bin/bash
set -e

echo "=== PDF Editor Installer for Ubuntu 24.04 ==="

# System dependencies
sudo apt-get update
sudo apt-get install -y \
    python3 python3-pip python3-venv \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-por \
    libgl1 libglib2.0-0 \
    xdg-utils

# Create virtual environment
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

python3 -m venv venv
source venv/bin/activate

pip install --upgrade pip
pip install PyQt6 PyMuPDF pikepdf Pillow pytesseract reportlab

echo ""
echo "Installation complete!"
echo "Run with: ./run.sh"

# Create run script
cat > run.sh << 'EOF'
#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"
source venv/bin/activate
python main.py "$@"
EOF
chmod +x run.sh

echo "Desktop entry:"
echo "  sudo cp pdf_editor.desktop /usr/share/applications/"
