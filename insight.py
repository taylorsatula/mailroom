#!/usr/bin/env python3
"""
Maildir Email Analyzer
Analyzes email folders to identify patterns using Ollama LLM
"""

import os
import random
import email
import email.policy
from email import message_from_binary_file
from pathlib import Path
import chardet
import re
from html import unescape
from bs4 import BeautifulSoup
import json
import time
from typing import List, Dict, Optional
import requests
import gzip

class EmailParser:
    """Robust email parser for Maildir format"""
    
    @staticmethod
    def extract_text_from_html(html_content: str) -> str:
        """Extract plain text from HTML content"""
        soup = BeautifulSoup(html_content, 'html.parser')
        # Remove script and style elements
        for script in soup(["script", "style"]):
            script.decompose()
        # Get text
        text = soup.get_text()
        # Break into lines and remove leading/trailing space
        lines = (line.strip() for line in text.splitlines())
        # Break multi-headlines into a line each
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        # Drop blank lines
        text = '\n'.join(chunk for chunk in chunks if chunk)
        return text
    
    @staticmethod
    def decode_payload(payload: bytes, charset: Optional[str] = None) -> str:
        """Decode email payload with fallback encoding detection"""
        if charset:
            try:
                return payload.decode(charset, errors='replace')
            except (LookupError, UnicodeDecodeError):
                pass
        
        # Try to detect encoding
        detected = chardet.detect(payload)
        if detected['encoding']:
            try:
                return payload.decode(detected['encoding'], errors='replace')
            except (LookupError, UnicodeDecodeError):
                pass
        
        # Fallback attempts
        for encoding in ['utf-8', 'latin-1', 'iso-8859-1', 'windows-1252', 'ascii']:
            try:
                return payload.decode(encoding, errors='replace')
            except UnicodeDecodeError:
                continue
        
        # Last resort
        return payload.decode('utf-8', errors='ignore')
    
    @staticmethod
    def extract_body(msg: email.message.Message) -> str:
        """Extract body text from email message"""
        body_parts = []
        
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition", ""))
                
                # Skip attachments
                if "attachment" in content_disposition:
                    continue
                
                if content_type == "text/plain":
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset()
                        text = EmailParser.decode_payload(payload, charset)
                        body_parts.append(text)
                
                elif content_type == "text/html":
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset()
                        html = EmailParser.decode_payload(payload, charset)
                        text = EmailParser.extract_text_from_html(html)
                        body_parts.append(text)
        else:
            # Single part message
            content_type = msg.get_content_type()
            payload = msg.get_payload(decode=True)
            
            if payload:
                charset = msg.get_content_charset()
                text = EmailParser.decode_payload(payload, charset)
                
                if content_type == "text/html":
                    text = EmailParser.extract_text_from_html(text)
                
                body_parts.append(text)
        
        # Join all parts and clean up
        body = '\n\n'.join(body_parts)
        # Remove excessive whitespace
        body = re.sub(r'\n{3,}', '\n\n', body)
        body = body.strip()
        
        return body[:5000]  # Limit body length for analysis

    @staticmethod
    def parse_email(file_path: Path) -> Optional[Dict[str, str]]:
        """Parse a single email file, handling gzip compression"""
        try:
            # Read the file
            with open(file_path, 'rb') as f:
                data = f.read()
            
            # Check if it's gzip compressed (magic bytes: 1f8b)
            if data[:2] == b'\x1f\x8b':
                try:
                    data = gzip.decompress(data)
                except Exception as e:
                    print(f"Error decompressing {file_path}: {str(e)}")
                    return None
            
            # Parse email from the (possibly decompressed) data
            msg = email.message_from_bytes(data, policy=email.policy.default)
            
            # Extract headers
            from_header = str(msg.get('From', ''))
            subject = str(msg.get('Subject', ''))
            
            # Decode subject if needed
            if subject.startswith('=?'):
                decoded_parts = []
                for part, encoding in email.header.decode_header(subject):
                    if isinstance(part, bytes):
                        decoded_parts.append(part.decode(encoding or 'utf-8', errors='replace'))
                    else:
                        decoded_parts.append(part)
                subject = ' '.join(decoded_parts)
            
            # Extract body
            body = EmailParser.extract_body(msg)
            
            # Clean up and truncate if needed
            from_header = from_header[:200]
            subject = subject[:200]
            
            return {
                'from': from_header,
                'subject': subject,
                'body': body
            }
            
        except Exception as e:
            print(f"Error parsing {file_path}: {str(e)}")
            return None


class OllamaAnalyzer:
    """Analyze emails using Ollama API"""
    
    def __init__(self, model: str = "hermes3:8b", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url
        self.api_url = f"{base_url}/api/generate"
    
    def analyze_batch(self, emails: List[Dict[str, str]], folder_name: str) -> str:
        """Analyze a batch of emails from a folder"""
        # Prepare email summaries
        email_summaries = []
        for i, email_data in enumerate(emails[:10]):  # Limit to 10 emails per batch
            summary = f"Email {i+1}:\n"
            summary += f"From: {email_data['from']}\n"
            summary += f"Subject: {email_data['subject']}\n"
            summary += f"Body preview: {email_data['body'][:200]}...\n"
            email_summaries.append(summary)
        
        prompt = f"""Analyze these email samples from the '{folder_name}' folder and identify patterns.

{chr(10).join(email_summaries)}

Based on these samples, describe:
1. What types of emails go in this folder
2. Common patterns in sender addresses
3. Common patterns in subject lines
4. Common patterns in content
5. Key distinguishing features

Be concise and focus on actionable patterns that could help classify future emails."""

        try:
            response = requests.post(
                self.api_url,
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False
                },
                timeout=60
            )
            
            if response.status_code == 200:
                return response.json().get('response', 'No analysis available')
            else:
                return f"Error: Ollama API returned status {response.status_code}"
                
        except requests.exceptions.ConnectionError:
            return "Error: Cannot connect to Ollama. Make sure it's running (ollama serve)"
        except Exception as e:
            return f"Error analyzing batch: {str(e)}"
    
    def progressive_analysis(self, all_emails: List[Dict[str, str]], folder_name: str) -> str:
        """Progressively analyze emails in batches to build understanding"""
        if not all_emails:
            return "No emails to analyze"
        
        analyses = []
        batch_size = 10
        
        # Analyze in batches
        for i in range(0, min(len(all_emails), 50), batch_size):
            batch = all_emails[i:i+batch_size]
            print(f"  Analyzing batch {i//batch_size + 1}...")
            
            analysis = self.analyze_batch(batch, folder_name)
            analyses.append(analysis)
            
            # Small delay to avoid overwhelming Ollama
            time.sleep(1)
        
        # Synthesize all analyses
        if len(analyses) > 1:
            synthesis_prompt = f"""Here are multiple analyses of emails from the '{folder_name}' folder:

{chr(10).join(f"Analysis {i+1}:\\n{a}" for i, a in enumerate(analyses))}

Synthesize these into a single, comprehensive description of what types of emails belong in this folder.
Focus on the most consistent and distinguishing patterns."""

            try:
                response = requests.post(
                    self.api_url,
                    json={
                        "model": self.model,
                        "prompt": synthesis_prompt,
                        "stream": False
                    },
                    timeout=60
                )
                
                if response.status_code == 200:
                    return response.json().get('response', analyses[0])
                else:
                    return analyses[0]  # Return first analysis as fallback
                    
            except Exception:
                return analyses[0]  # Return first analysis as fallback
        
        return analyses[0] if analyses else "No analysis available"


def main():
    # Configuration
    base_path = Path("/Users/taylut/Downloads/taylor")
    
    folders_to_analyze = [
        "Customer Support",
        "Disposible Messages",
        "From Humans",
        "From Myself",
        "High Priority",
        "Newsletters",
        "Notifications",
        "Orders",
        "Receipts",
        "Unsolicited",
        "spam"
    ]
    
    # Initialize components
    parser = EmailParser()
    analyzer = OllamaAnalyzer()
    
    # Results storage
    results = {}
    
    print("Starting Maildir Email Analysis")
    print("=" * 50)
    
    for folder_name in folders_to_analyze:
        # Convert folder name to Maildir format (add dot prefix)
        maildir_folder = f".{folder_name}"
        folder_path = base_path / maildir_folder
        
        if not folder_path.exists():
            print(f"\nFolder not found: {folder_path}")
            continue
        
        print(f"\nAnalyzing folder: {folder_name}")
        print("-" * 30)
        
        # Collect email files from cur/ and new/ subdirectories
        email_files = []
        for subdir in ['cur', 'new']:
            subdir_path = folder_path / subdir
            if subdir_path.exists():
                email_files.extend(list(subdir_path.glob('*')))
        
        if not email_files:
            print(f"  No emails found in {folder_name}")
            continue
        
        print(f"  Found {len(email_files)} emails")
        
        # Sample up to 50 emails randomly
        sample_size = min(50, len(email_files))
        sampled_files = random.sample(email_files, sample_size)
        
        # Parse emails
        print(f"  Parsing {sample_size} sampled emails...")
        parsed_emails = []
        for email_file in sampled_files:
            email_data = parser.parse_email(email_file)
            if email_data:
                parsed_emails.append(email_data)
        
        print(f"  Successfully parsed {len(parsed_emails)} emails")
        
        if parsed_emails:
            # Analyze with Ollama
            print(f"  Analyzing patterns with Ollama...")
            analysis = analyzer.progressive_analysis(parsed_emails, folder_name)
            results[folder_name] = {
                'total_emails': len(email_files),
                'analyzed_emails': len(parsed_emails),
                'analysis': analysis
            }
            
            # Print summary
            print(f"\n  Analysis for {folder_name}:")
            print("  " + "\n  ".join(analysis.split('\n')[:5]))  # First 5 lines
            print("  ...")
        else:
            print(f"  Could not parse any emails from {folder_name}")
    
    # Save results
    output_file = base_path / "email_folder_analysis.json"
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"\n\nAnalysis complete! Results saved to: {output_file}")
    
    # Also save a readable report
    report_file = base_path / "email_folder_analysis_report.txt"
    with open(report_file, 'w') as f:
        f.write("Email Folder Analysis Report\n")
        f.write("=" * 50 + "\n\n")
        
        for folder_name, data in results.items():
            f.write(f"Folder: {folder_name}\n")
            f.write(f"Total emails: {data['total_emails']}\n")
            f.write(f"Analyzed: {data['analyzed_emails']}\n\n")
            f.write("Analysis:\n")
            f.write(data['analysis'])
            f.write("\n\n" + "-" * 50 + "\n\n")
    
    print(f"Readable report saved to: {report_file}")


if __name__ == "__main__":
    main()