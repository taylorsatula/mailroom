~# Email Categorization with AI

An experimental email categorization system that achieved **82.4% accuracy** on 250 test emails using Claude Sonnet 4 with extended thinking.

> **Note**: These files are raw uploads from an active project and are not production-ready. They will be refined and improved in future iterations.

## Overview

This project consists of two main components:
1. **insight.py** - Analyzes email folders to identify patterns using Ollama LLM
2. **email_categorizer.py** - Uses Claude Sonnet to categorize emails based on learned patterns

## Performance

- **82.4% accuracy** on 250 test emails
- 6 folder categories: Customer Support, Disposable Messages, Emails From Humans, Notifications, Transactional, Unsolicited
- Uses Claude's extended thinking capability (1024 token budget) for improved reasoning

## Setup

### Prerequisites
```bash
# For insight.py
ollama pull hermes3:8b
ollama serve

# For email_categorizer.py
export ANTHROPIC_API_KEY='your-api-key'
pip install anthropic beautifulsoup4 chardet
```

### Current Format

The scripts currently work with Maildir format (folders with `cur/` and `new/` subdirectories).

### Converting from MBOX

To use with MBOX files, you'll need to convert them first:

#### Option 1: Using mb2md (Recommended)
```bash
# Install mb2md
brew install mb2md  # macOS
# or
apt-get install mb2md  # Linux

# Convert MBOX to Maildir
mb2md -s /path/to/inbox.mbox -d /path/to/maildir/
```

#### Option 2: Using Python's mailbox module
```python
import mailbox

# Convert MBOX to Maildir
mbox = mailbox.mbox('/path/to/inbox.mbox')
maildir = mailbox.Maildir('/path/to/maildir/', create=True)

for key, msg in mbox.items():
    maildir.add(msg)
```

#### Option 3: Modify the parser (Future Enhancement)
The parser could be modified to read MBOX directly:
```python
import mailbox

def parse_mbox(mbox_path):
    mbox = mailbox.mbox(mbox_path)
    emails = []
    for msg in mbox:
        emails.append({
            'from': msg['From'],
            'subject': msg['Subject'],
            'body': extract_body(msg)
        })
    return emails
```

## Usage

### Step 1: Generate Folder Analysis
```bash
python insight.py
```
This will:
- Analyze emails in each folder
- Generate `email_folder_analysis.json` with pattern descriptions
- Create a human-readable report

### Step 2: Test Categorization
```bash
python email_categorizer.py
```
This will:
- Load the folder analysis
- Test categorization on 250 random emails
- Report accuracy and common misclassifications
- Save results to `categorization_results_claude.json`

## Key Features

- **Gzip Support**: Handles compressed email files
- **Robust Parsing**: Multiple encoding fallbacks
- **Extended Thinking**: Uses Claude's thinking capability for better reasoning
- **Mistake Analysis**: Analyzes why misclassifications occur
- **Stratified Sampling**: Ensures balanced representation from all folders

## Future Improvements

- [ ] Direct MBOX support
- [ ] Production-ready error handling
- [ ] Configuration file support
- [ ] Real-time categorization API
- [ ] Better handling of edge cases
- [ ] Support for more folder structures
- [ ] Integration with email clients

## License

This is experimental code shared for demonstration purposes.~
