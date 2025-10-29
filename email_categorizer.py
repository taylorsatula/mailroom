#!/usr/bin/env python3
"""
Email Categorization Test v2 - Using Claude Sonnet with Extended Thinking
Achieved 82.4% accuracy on 250 emails
"""

import os
import random
import email
import email.policy
from pathlib import Path
import json
import time
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import gzip
from anthropic import Anthropic


class EmailParser:
    """Email parser that handles gzip compression and various encodings"""
    
    @staticmethod
    def parse_email(file_path: Path) -> Optional[Dict[str, str]]:
        """Parse an email file, handling gzip compression"""
        try:
            with open(file_path, 'rb') as f:
                data = f.read()
            
            # Check if it's gzip compressed (magic bytes: 1f8b)
            if data[:2] == b'\x1f\x8b':
                try:
                    data = gzip.decompress(data)
                except Exception as e:
                    print(f"Error decompressing {file_path}: {str(e)}")
                    return None
            
            # Parse the email
            msg = email.message_from_bytes(data, policy=email.policy.default)
            
            # Extract fields
            from_addr = str(msg.get('From', ''))
            to_addr = str(msg.get('To', ''))
            subject = str(msg.get('Subject', ''))
            
            # Get body
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        try:
                            body = part.get_payload(decode=True).decode('utf-8', errors='ignore')
                            break
                        except:
                            pass
            else:
                try:
                    body = msg.get_payload(decode=True).decode('utf-8', errors='ignore')
                except:
                    body = str(msg.get_payload())
            
            return {
                'from': from_addr,
                'to': to_addr,
                'subject': subject,
                'body': body[:2000]  # Limit body size
            }
            
        except Exception as e:
            print(f"Error parsing {file_path}: {str(e)}")
            return None


class EmailCategorizer:
    """Email categorizer using Claude Sonnet with extended thinking"""
    
    def __init__(self, analysis_file: Path):
        """Initialize with folder analysis"""
        api_key = os.environ.get('ANTHROPIC_API_KEY')
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")
        
        self.client = Anthropic(api_key=api_key)
        self.model = "claude-sonnet-4-20250514"
        
        # Load the analysis
        with open(analysis_file, 'r') as f:
            self.analysis = json.load(f)
        
        self.folders = list(self.analysis.keys())
        
        # Build folder descriptions from analysis
        self.folder_descriptions = self._build_descriptions()
    
    def _build_descriptions(self) -> Dict[str, str]:
        """Build concise folder descriptions from analysis"""
        descriptions = {}
        
        for folder, data in self.analysis.items():
            desc_parts = []
            
            # Key patterns
            if 'key_patterns' in data:
                patterns = data['key_patterns'][:3]  # Top 3
                if patterns:
                    desc_parts.append(f"Patterns: {', '.join(patterns)}")
            
            # Common senders
            if 'common_senders' in data:
                senders = [s['domain'] for s in data['common_senders'][:3]]
                if senders:
                    desc_parts.append(f"From: {', '.join(senders)}")
            
            # Subject patterns
            if 'subject_patterns' in data:
                subjects = data['subject_patterns'][:3]
                if subjects:
                    desc_parts.append(f"Subjects: {', '.join(subjects)}")
            
            descriptions[folder] = " | ".join(desc_parts)
        
        return descriptions
    
    def categorize_email(self, email_data: Dict[str, str]) -> Tuple[str, str]:
        """Categorize a single email using Claude with extended thinking"""
        
        # Build the prompt
        folder_list = "\n".join([f"- {folder}: {desc}" 
                                 for folder, desc in self.folder_descriptions.items()])
        
        prompt = f"""You are categorizing emails into folders.

Available folders and their characteristics:
{folder_list}

Email to categorize:
From: {email_data['from']}
To: {email_data['to']}
Subject: {email_data['subject']}
Body: {email_data['body'][:500]}...

Think carefully about which folder this email belongs in, then respond with ONLY the folder name."""
        
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                temperature=1,  # Required when thinking is enabled
                thinking={
                    "type": "enabled",
                    "budget_tokens": 1024
                },
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            
            # Extract the text response
            for block in response.content:
                if block.type == "text":
                    predicted = block.text.strip()
                    # Handle any extra text
                    for folder in self.folders:
                        if folder in predicted:
                            return folder, predicted
                    return predicted, predicted
            
            return "Error: No text in response", ""
            
        except Exception as e:
            return f"Error: {str(e)}", ""
    
    def analyze_mistake(self, email_data: Dict[str, str], predicted: str, actual: str) -> str:
        """Analyze why a mistake occurred"""
        
        prompt = f"""An email was misclassified.

Predicted: {predicted}
Actual: {actual}

Email:
From: {email_data['from']}
Subject: {email_data['subject']}
Body: {email_data['body'][:300]}...

Briefly explain why this mistake might have occurred and what distinguishes these two categories."""
        
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=512,
                temperature=1,
                thinking={
                    "type": "enabled",
                    "budget_tokens": 512
                },
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            
            for block in response.content:
                if block.type == "text":
                    return block.text.strip()
            
            return "No analysis generated"
            
        except Exception as e:
            return f"Error: {str(e)}"


def collect_emails(base_path: Path, sample_size: int = 250) -> List[Tuple[Dict[str, str], str]]:
    """Collect stratified sample of emails from folders"""
    
    # Get all folders
    folders = [d for d in base_path.iterdir() if d.is_dir() and not d.name.startswith('.')]
    
    # Calculate per-folder sample size
    per_folder = sample_size // len(folders)
    
    all_emails = []
    
    for folder in folders:
        folder_emails = []
        
        # Collect email files from cur and new
        for subdir in ['cur', 'new']:
            subdir_path = folder / subdir
            if subdir_path.exists():
                files = list(subdir_path.iterdir())
                folder_emails.extend(files)
        
        # Random sample from this folder
        if len(folder_emails) > per_folder:
            sampled = random.sample(folder_emails, per_folder)
        else:
            sampled = folder_emails
        
        # Parse emails
        for email_file in sampled:
            email_data = EmailParser.parse_email(email_file)
            if email_data:
                all_emails.append((email_data, folder.name))
    
    # Shuffle to mix folders
    random.shuffle(all_emails)
    
    return all_emails[:sample_size]


def main():
    base_path = Path("/Users/taylut/Downloads/taylor 2")
    analysis_file = base_path / "email_folder_analysis.json"
    
    # Initialize categorizer
    print("Initializing Email Categorizer...")
    categorizer = EmailCategorizer(analysis_file)
    
    print("Email Categorization Test v2 (Claude Sonnet)")
    print("=" * 50)
    print(f"Model: {categorizer.model}")
    print(f"Thinking budget: 1024 tokens")
    print(f"Folders: {', '.join(categorizer.folders)}")
    print()
    
    # Collect emails
    print("Collecting emails...")
    emails = collect_emails(base_path, sample_size=250)
    print(f"Collected {len(emails)} emails")
    print("-" * 50)
    
    # Test categorization
    results = []
    mistakes = []
    confusion_matrix = defaultdict(lambda: defaultdict(int))
    
    for i, (email_data, true_folder) in enumerate(emails):
        predicted_folder, _ = categorizer.categorize_email(email_data)
        
        correct = predicted_folder == true_folder
        results.append({
            'email_num': i + 1,
            'subject': email_data['subject'],
            'true': true_folder,
            'predicted': predicted_folder,
            'correct': correct
        })
        
        if not correct:
            mistakes.append((email_data, predicted_folder, true_folder))
        
        confusion_matrix[true_folder][predicted_folder] += 1
        
        status = "✓" if correct else "✗"
        print(f"Email {i+1}/{len(emails)}... {status} {true_folder} -> {predicted_folder}")
        
        time.sleep(0.5)  # Rate limiting
    
    # Calculate accuracy
    correct = sum(1 for r in results if r['correct'])
    accuracy = correct / len(results)
    
    print()
    print("=" * 50)
    print(f"Accuracy: {accuracy:.1%} ({correct}/{len(results)})")
    print()
    
    # Per-folder accuracy
    print("Per-Folder Performance:")
    print("-" * 30)
    for folder in categorizer.folders:
        folder_results = [r for r in results if r['true'] == folder]
        if folder_results:
            folder_correct = sum(1 for r in folder_results if r['correct'])
            folder_accuracy = folder_correct / len(folder_results) * 100
            print(f"{folder:20} {folder_accuracy:5.1f}% ({folder_correct}/{len(folder_results)})")
    
    # Common confusions
    print()
    print("Common Misclassifications:")
    print("-" * 30)
    confusions = []
    for true_f in categorizer.folders:
        for pred_f in categorizer.folders:
            if true_f != pred_f and confusion_matrix[true_f][pred_f] > 0:
                count = confusion_matrix[true_f][pred_f]
                confusions.append((count, true_f, pred_f))
    
    for count, true_f, pred_f in sorted(confusions, reverse=True)[:5]:
        print(f"  {true_f} → {pred_f}: {count} times")
    
    # Analyze some mistakes
    if mistakes:
        print("\nAnalyzing Sample Mistakes...")
        print("-" * 50)
        
        sample_mistakes = random.sample(mistakes, min(3, len(mistakes)))
        
        for email_data, predicted, actual in sample_mistakes:
            print(f"\nSubject: {email_data['subject'][:60]}...")
            print(f"Predicted: {predicted} | Actual: {actual}")
            
            analysis = categorizer.analyze_mistake(email_data, predicted, actual)
            print(f"Analysis: {analysis[:200]}...")
            
            time.sleep(0.5)
    
    # Save results
    results_data = {
        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
        'model': categorizer.model,
        'thinking_tokens': 1024,
        'accuracy': accuracy,
        'total_emails': len(results),
        'correct': correct,
        'confusion_matrix': dict(confusion_matrix),
        'sample_mistakes': [
            {
                'subject': r['subject'],
                'true': r['true'],
                'predicted': r['predicted']
            }
            for r in results if not r['correct']
        ][:10]
    }
    
    output_path = base_path / "categorization_results_claude.json"
    with open(output_path, 'w') as f:
        json.dump(results_data, f, indent=2)
    
    print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    main()
