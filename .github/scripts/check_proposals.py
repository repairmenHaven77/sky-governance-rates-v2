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
    headers = {
        "User-Agent": "SkyGovernanceBot/1.0 (GitHub Actions)",
        "Accept": "application/json",
    }
    
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode('utf-8'))
    except Exception as e:
        print(f"Error fetching {url}: {e}")
        return None


def fetch_page(url: str) -> str:
    """Fetch HTML page."""
    headers = {
        "User-Agent": "SkyGovernanceBot/1.0 (GitHub Actions)",
        "Accept": "text/html",
    }
    
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read().decode('utf-8', errors='replace')
    except Exception as e:
        print(f"Error fetching {url}: {e}")
        return ""


def load_seen() -> Set[str]:
    """Load previously seen proposal IDs."""
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text())
            return set(data.get("seen_ids", []))
        except Exception as e:
            print(f"Error loading state: {e}")
    return set()


def save_seen(seen_ids: Set[str]):
    """Save seen proposal IDs."""
    DATA_FILE.write_text(json.dumps({
        "seen_ids": list(seen_ids),
        "last_updated": datetime.now(timezone.utc).isoformat()
    }, indent=2))


def load_staking_state() -> Dict:
    """Load previous staking rates."""
    if STAKING_STATE_FILE.exists():
        try:
            return json.loads(STAKING_STATE_FILE.read_text())
        except Exception as e:
            print(f"Error loading staking state: {e}")
    return {}


def save_staking_state(state: Dict):
    """Save staking rates state."""
    STAKING_STATE_FILE.write_text(json.dumps({
        **state,
        "last_updated": datetime.now(timezone.utc).isoformat()
    }, indent=2))


def get_build_id() -> Optional[str]:
    """Extract current Next.js build ID from the main page."""
    html = fetch_page(f"{BASE_URL}/polling")
    if not html:
        return None
    
    match = re.search(r'/_next/data/([^/]+)/', html)
    if match:
        return match.group(1)
    
    match = re.search(r'"buildId":"([^"]+)"', html)
    if match:
        return match.group(1)
    
    return "7op1Yvch9skVrol9lkP0B"


def extract_title_from_url(url: str) -> str:
    """Extract readable title from markdown URL."""
    match = re.search(r'/([^/]+)\.md$', url)
    if match:
        slug = match.group(1)
        slug = re.sub(r'^\d{4}-\d{2}-\d{2}-', '', slug)
        return slug.replace("-", " ").title()
    return "Unknown Proposal"


def parse_polls_from_api(data: Dict) -> List[Proposal]:
    """Parse polls from Next.js API response."""
    proposals = []
    
    page_props = data.get("pageProps", {})
    polls = page_props.get("polls", [])
    
    for poll in polls:
        poll_id = poll.get("pollId")
        slug = poll.get("slug", "")
        url_path = poll.get("url", "")
        
        title = extract_title_from_url(url_path)
        if "title" in poll and poll["title"]:
            title = poll["title"]
        
        start_date = poll.get("startDate", "")
        end_date = poll.get("endDate", "")
        
        end_display = None
        if end_date:
            try:
                dt = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                end_display = dt.strftime("%Y-%m-%d %H:%M UTC")
            except ValueError:
                end_display = end_date
        
        url = f"{BASE_URL}/polling/{slug}"
        prop_id = f"poll-{poll_id}"
        
        description = f"Governance poll (ID: {poll_id})"
        if "parameters" in poll:
            victory = poll["parameters"].get("victoryConditions", [])
            if victory:
                description += f" | Victory: {len(victory)} condition(s)"
        
        categories = []
        title_lower = title.lower()
        if "atlas" in title_lower:
            categories.append("Atlas Edit")
        if "risk" in title_lower:
            categories.append("Risk Parameter")
        if "liquidation" in title_lower:
            categories.append("Liquidation")
        if "collateral" in title_lower:
            categories.append("Collateral")
        
        proposals.append(Proposal(
            id=prop_id,
            title=title,
            url=url,
            type_="poll",
            description=description,
            start_date=start_date,
            end_date=end_display,
            poll_id=poll_id,
            categories=categories
        ))
    
    return proposals


def parse_executives_from_api(data: Dict) -> List[Proposal]:
    """Parse executives from Next.js API response."""
    proposals = []
    
    page_props = data.get("pageProps", {})
    
    executives = page_props.get("executives", [])
    if not executives and "executive" in page_props:
        executives = [page_props["executive"]]
    if not executives and "latestExecutive" in page_props:
        executives = [page_props["latestExecutive"]]
    
    for exec_data in executives:
        title = exec_data.get("title", "")
        if not title:
            title = exec_data.get("spellAddress", "Unknown Executive")
        
        address = exec_data.get("address", "")
        spell_address = exec_data.get("spellAddress", "")
        
        if address:
            url = f"{BASE_URL}/executive/{address}"
        elif spell_address:
            url = f"{BASE_URL}/executive/{spell_address}"
        else:
            url = f"{BASE_URL}/executive"
        
        prop_id = f"exec-{address}" if address else f"exec-{spell_address}"
        
        date = exec_data.get("date", "")
        supporting = exec_data.get("supporting", "")
        
        description = "Executive spell proposal"
        if supporting:
            description += f" | {supporting} SKY supporting"
        
        proposals.append(Proposal(
            id=prop_id,
            title=title,
            url=url,
            type_="executive",
            description=description,
            start_date=date
        ))
    
    return proposals


def check_staking_rates() -> Tuple[List[StakingRate], str, Dict]:
    """
    Check for staking rate changes AND build hourly summary.
    
    Returns:
        - List of StakingRate with significant changes
        - String summary of all current rates
        - Updated state dict
    """
    new_rates = []
    previous_state = load_staking_state()
    
    print("\nFetching staking data...")
    staking_data = fetch_json(STAKING_API_URL)
    
    if not staking_data:
        print("  ✗ Failed to fetch staking data")
        return [], "❌ Could not fetch staking rates.", previous_state
    
    print(f"  ✓ Fetched {len(staking_data)} farms")
    
    # Build hourly summary
    summary_lines = ["<b>💰 Current Sky Staking Rates</b>\n"]
    
    for farm in staking_data:
        reward_token = farm.get("rewards_token_symbol", "UNKNOWN")
        current_apy = float(farm.get("apy", "0")) * 100
        total_staked = float(farm.get("total_staked", "0"))
        depositors = farm.get("depositors", 0)
        apy_change = float(farm.get("apy_change", "0")) * 100
        
        apy_change_pct = farm.get("apy_change_percentage")
        if apy_change_pct is not None:
            apy_change_pct = float(apy_change_pct)
        
        # Convert to percentage (API returns as decimal)
        current_apy_pct = current_apy
        apy_change_pct_abs = apy_change
        
        # Build summary line for this token
        asset_emojis = {"USDS": "💵", "SKY": "🪙", "SPK": "✨"}
        emoji = asset_emojis.get(reward_token, "💰")
        
        summary_lines.append(f"{emoji} <b>{reward_token}</b>: {current_apy_pct:.2f}% APY")
        summary_lines.append(f"   📊 {total_staked:,.0f} lsSKY | 👥 {depositors:,}")
        
        # Check if this is a significant change
        previous = previous_state.get(reward_token, {})
        previous_apy = previous.get("apy")
        
        SIGNIFICANT_CHANGE = 0.01
        
        if previous_apy is not None:
            apy_diff = abs(current_apy_pct - previous_apy)
            if apy_diff >= SIGNIFICANT_CHANGE:
                print(f"  ✓ SIGNIFICANT CHANGE: {reward_token} APY {previous_apy:.2f}% → {current_apy_pct:.2f}%")
                
                rate = StakingRate(
                    asset=reward_token,
                    rate=current_apy_pct,
                    rate_type="APY",
                    previous_rate=previous_apy,
                    change_abs=apy_change_pct_abs,
                    change_pct=apy_change_pct * 100 if apy_change_pct else None,
                    total_staked=total_staked,
                    depositors=depositors,
                    url=STAKING_PAGE_URL
                )
                new_rates.append(rate)
            else:
                print(f"  - {reward_token}: {current_apy_pct:.2f}% (no significant change)")
        else:
            print(f"  - {reward_token}: {current_apy_pct:.2f}% (first observation)")
        
        # Update state
        previous_state[reward_token] = {
            "apy": current_apy_pct,
            "total_staked": total_staked,
            "depositors": depositors,
            "last_seen": datetime.now(timezone.utc).isoformat()
        }
    
    summary = "\n".join(summary_lines)
    return new_rates, summary, previous_state


def check_proposals() -> List[Proposal]:
    """Check for new governance proposals."""
    seen_ids = load_seen()
    new_proposals = []
    
    print("\nFetching build ID...")
    build_id = get_build_id()
    if not build_id:
        print("WARNING: Could not get build ID, using fallback...")
        build_id = "7op1Yvch9skVrol9lkP0B"
    
    print(f"Build ID: {build_id}")
    
    # Check polls
    print("\nChecking polls via API...")
    poll_data = fetch_json(f"{BASE_URL}/_next/data/{build_id}/polling.json")
    if poll_data:
        polls = parse_polls_from_api(poll_data)
        for prop in polls:
            if prop.id not in seen_ids:
                seen_ids.add(prop.id)
                new_proposals.append(prop)
                print(f"  ✓ NEW POLL: {prop.title} (ID: {prop.poll_id})")
    else:
        print("  ✗ Failed to fetch polls API")
    
    # Check executives
    print("\nChecking executives via API...")
    exec_data = fetch_json(f"{BASE_URL}/_next/data/{build_id}/executive.json")
    if exec_data:
        executives = parse_executives_from_api(exec_data)
        for prop in executives:
            if prop.id not in seen_ids:
                seen_ids.add(prop.id)
                new_proposals.append(prop)
                print(f"  ✓ NEW EXECUTIVE: {prop.title}")
    else:
        print("  ✗ Failed to fetch executive API")
    
    if new_proposals:
        save_seen(seen_ids)
    
    return new_proposals


def main():
    """Main monitoring logic."""
    print("=" * 50)
    print("Sky Governance + Staking Monitor")
    print(f"Time: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 50)
    
    # Check governance
    print("\n" + "-" * 30)
    print("GOVERNANCE CHECK")
    print("-" * 30)
    new_proposals = check_proposals()
    
    for prop in new_proposals:
        print(f"\nSending governance alert: {prop.title}")
        send_telegram_message(prop.to_telegram_message())
        time.sleep(1)
    
    # Check staking
    print("\n" + "-" * 30)
    print("STAKING RATES CHECK")
    print("-" * 30)
    new_rates, staking_summary, updated_state = check_staking_rates()
    
    # Save state immediately
    save_staking_state(updated_state)
    
    # ALWAYS send hourly staking summary
    print("\nSending hourly staking summary...")
    send_telegram_message(staking_summary)
    
    # Also send detailed change alert if any rate changed significantly
    if new_rates:
        print(f"\n🎉 Found {len(new_rates)} significant rate change(s)!")
        for rate in new_rates:
            print(f"\nSending staking change alert: {rate.asset}")
            send_telegram_message(rate.to_telegram_message())
            time.sleep(1)
    
    if not new_proposals and not new_rates:
        print("\nNo new proposals or rate changes. Hourly summary sent.")
    
    print("\nDone!")


if __name__ == "__main__":
    main()
