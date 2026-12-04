#!/usr/bin/env python3
"""
Sky Governance + Staking Alert Script
Monitors governance proposals AND sends hourly staking rate summaries.
"""

import os
import json
import re
from datetime import datetime, timezone
from typing import List, Optional, Set, Dict, Tuple
from pathlib import Path
import urllib.request
import time


# Configuration
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
DATA_FILE = Path("sky_governance_seen.json")
STAKING_STATE_FILE = Path("sky_staking_state.json")

BASE_URL = "https://vote.sky.money"
STAKING_API_URL = "https://info-sky.blockanalitica.com/farms/staked/?days_ago=1&format=json"
STAKING_PAGE_URL = "https://info.skyeco.com/staking"


class Proposal:
    """Represents a governance proposal."""
    
    def __init__(self, id: str, title: str, url: str, type_: str,
                 description: str, start_date: Optional[str] = None,
                 end_date: Optional[str] = None,
                 poll_id: Optional[int] = None,
                 categories: Optional[List[str]] = None):
        self.id = id
        self.title = title
        self.url = url
        self.type = type_
        self.description = description
        self.start_date = start_date
        self.end_date = end_date
        self.poll_id = poll_id
        self.categories = categories or []
    
    def to_telegram_message(self) -> str:
        """Convert to Telegram HTML message."""
        emoji = "🏛️" if self.type == "executive" else "📊"
        
        title = self.title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        desc = self.description[:400].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        
        message = f"""{emoji} <b>New Sky Governance {self.type.upper()}</b>

<b>{title}</b>

{desc}{'...' if len(self.description) > 400 else ''}

🔗 <a href="{self.url}">View on vote.sky.money</a>"""
        
        if self.poll_id:
            message += f"\n\n🆔 Poll ID: {self.poll_id}"
        
        if self.categories:
            cats = " | ".join(self.categories[:5])
            message += f"\n\n🏷 {cats}"
        
        if self.end_date:
            message += f"\n\n⏳ Ends: {self.end_date}"
        
        return message


class StakingRate:
    """Represents staking rate data."""
    
    def __init__(self, asset: str, rate: float, rate_type: str,
                 previous_rate: Optional[float] = None,
                 change_abs: float = 0.0,
                 change_pct: Optional[float] = None,
                 total_staked: Optional[float] = None,
                 depositors: Optional[int] = None,
                 url: str = ""):
        self.asset = asset
        self.rate = rate
        self.rate_type = rate_type
        self.previous_rate = previous_rate
        self.change_abs = change_abs
        self.change_pct = change_pct
        self.total_staked = total_staked
        self.depositors = depositors
        self.url = url
    
    def to_telegram_message(self) -> str:
        """Convert to Telegram HTML message."""
        asset_emojis = {
            "USDS": "💵",
            "SKY": "🪙",
            "SPK": "✨"
        }
        emoji = asset_emojis.get(self.asset, "💰")
        
        direction_emoji = "📈" if self.change_abs > 0 else "📉" if self.change_abs < 0 else "➡️"
        
        message = f"""{emoji} <b>Sky Staking Rate Change</b>

<b>{self.asset} {self.rate_type}</b>

{direction_emoji} <b>{self.rate:.2f}%</b>"""
        
        if self.change_abs != 0:
            change_emoji = "🟢" if self.change_abs > 0 else "🔴"
            message += f"\n\n{change_emoji} Change: {self.change_abs:+.4f}%"
            if self.change_pct is not None:
                message += f" ({self.change_pct:+.2f}%)"
        
        if self.previous_rate is not None:
            message += f"\nPrevious: {self.previous_rate:.2f}%"
        
        if self.total_staked is not None:
            message += f"\n\n📊 Total Staked: {self.total_staked:,.2f} lsSKY"
        
        if self.depositors is not None:
            message += f"\n👥 Depositors: {self.depositors:,}"
        
        if self.url:
            message += f'\n\n🔗 <a href="{self.url}">View on info.skyeco.com</a>'
        
        return message


def send_telegram_message(text: str) -> bool:
    """Send a message via Telegram Bot API."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("ERROR: Telegram token or chat ID not set!")
        return False
    
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    
    data = json.dumps(payload).encode('utf-8')
    headers = {
        "Content-Type": "application/json",
        "Content-Length": str(len(data))
    }
    
    try:
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode('utf-8'))
            if result.get("ok"):
                print("Telegram notification sent successfully")
                return True
            else:
                print(f"Telegram API error: {result}")
                return False
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")
        return False


def fetch_json(url: str) -> Optional[Dict]:
    """Fetch JSON from URL."""
  
