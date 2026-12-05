#!/usr/bin/env python3
"""
Sky Governance + Staking Alert Script
Monitors governance proposals AND sends hourly staking summaries.
Uses JSON + HTML fallback for maximum reliability.
"""

import os
import json
import re
import hashlib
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

    def __repr__(self):
        return f"Proposal(id={self.id}, title={self.title[:40]}...)"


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
    """Load previously seen proposal IDs and sanitize bad entries."""
    seen = set()
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text())
            raw = data.get("seen_ids", [])
            for item in raw:
                # Remove broken IDs like "exec-" that match everything
                if item and item != "exec-" and item != "exec-":
                    seen.add(item)
                else:
                    print(f"  Removed broken ID from state: '{item}'")
        except Exception as e:
            print(f"Error loading state: {e}")
    return seen


def save_seen(seen_ids: Set[str]):
    """Save seen proposal IDs."""
    DATA_FILE.write_text(json.dumps({
        "seen_ids": sorted(list(seen_ids)),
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


def generate_exec_id(title: str, address: str = "", spell_address: str = "") -> str:
    """Generate a unique, stable ID for an executive."""
    if address:
        return f"exec-{address}"
    if spell_address:
        return f"exec-{spell_address}"
    # Hash the title so each unique exec gets its own ID
    h = hashlib.sha256(title.encode()).hexdigest()[:16]
    return f"exec-hash-{h}"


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
    
    return None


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
    """
    Parse executives from Next.js API response.
    Returns list of Proposal objects.
    """
    proposals = []
    
    page_props = data.get("pageProps", {})
    
    # Try multiple possible field names
    executives = page_props.get("executives", [])
    if not executives and "executive" in page_props:
        executives = [page_props["executive"]]
    if not executives and "latestExecutive" in page_props:
        executives = [page_props["latestExecutive"]]
    if not executives and "executiveProposals" in page_props:
        executives = page_props["executiveProposals"]
    
    print(f"  Found {len(executives)} executive(s) in JSON")
    
    for exec_data in executives:
        if not isinstance(exec_data, dict):
            continue
            
        title = exec_data.get("title", "")
        if not title:
            title = exec_data.get("spellAddress", exec_data.get("address", "Unknown Executive"))
        
        address = exec_data.get("address", "")
        spell_address = exec_data.get("spellAddress", "")
        slug = exec_data.get("slug", exec_data.get("id", ""))
        
        if address:
            url = f"{BASE_URL}/executive/{address}"
        elif spell_address:
            url = f"{BASE_URL}/executive/{spell_address}"
        elif slug:
            url = f"{BASE_URL}/executive/{slug}"
        else:
            url = f"{BASE_URL}/executive"
        
        prop_id = generate_exec_id(title, address, spell_address)
        
        date = exec_data.get("date", "")
        supporting = exec_data.get("supporting", exec_data.get("skySupporting", ""))
        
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


def parse_executives_from_html(html: str) -> List[Proposal]:
    """
    Fallback: Parse executives directly from /executive HTML page.
    This is more reliable when Next.js JSON is stale.
    """
    proposals = []
    
    if not html:
        return proposals
    
    # Find the first/main executive on the page
    # Pattern: ### Title... followed by description and eventually SKY Supporting
    
    # Try to find the first executive block
    # Look for h3 or ### pattern with " - Month Day, Year" or " - 202"
    blocks = re.split(r'(?:\n|<hr/?>)\s*(?=(?:### |<h[23][^>]*>))', html)
    
    for block in blocks[:3]:  # Only check first few blocks to avoid old ones
        if not block:
            continue
            
        # Extract title
        title_match = re.search(r'###\s+([^\n<]+(?:Spell|Vote|Parameter|Updates|Transfer|Upgrade|Penalty|Incentive|Funding|Whitelisting|Activation|Resolution|Agreement|Proxy)[^\n<]*)', block)
        if not title_match:
            # Try HTML h3 tag
            title_match = re.search(r'<h[23][^>]*>([^<]+(?:Spell|Vote|Updates|Transfer)[^<]*)</h[23]>', block)
        
        if not title_match:
            continue
            
        title = re.sub(r'<[^>]+>', '', title_match.group(1)).strip()
        if not title or "View executive details" in title or "View Details" in title:
            continue
        
        # Extract URL path
        path_match = re.search(r'href="(/executive/[^"]+)"', block)
        path = path_match.group(1) if path_match else "/executive"
        url = f"{BASE_URL}{path}"
        
        # Extract supporting amount
        supporting_match = re.search(r'([\d,]+)\s*SKY\s*Supporting', block)
        supporting = supporting_match.group(1) if supporting_match else ""
        
        # Extract description (text before Supporting or View Details)
        desc_match = re.search(r'(?:###[^\n]+|</h[23]>)\s*(?:<p>)?([^<\n]{10,500}?)(?=\[|<a|View|SKY)', block, re.DOTALL)
        description = desc_match.group(1).strip() if desc_match else "Executive spell proposal"
        description = re.sub(r'<[^>]+>', '', description)
        
        prop_id = generate_exec_id(title, "", path)  # use path as pseudo-address
        
        proposals.append(Proposal(
            id=prop_id,
            title=title,
            url=url,
            type_="executive",
            description=description + (f" | {supporting} SKY supporting" if supporting else ""),
            start_date=datetime.now(timezone.utc).strftime("%Y-%m-%d")
        ))
    
    print(f"  HTML fallback found {len(proposals)} executive(s)")
    return proposals


def check_executives() -> List[Proposal]:
    """Check for new executives using JSON + HTML fallback."""
    seen_ids = load_seen()
    new_proposals = []
    
    print("\nFetching build ID...")
    build_id = get_build_id()
    if not build_id:
        print("WARNING: Could not get build ID, using fallback...")
        build_id = "7op1Yvch9skVrol9lkP0B"
    
    print(f"Build ID: {build_id}")
    
    # Source 1: Check index.json for latestExecutive
    print("\n[Source 1] Checking index.json for latestExecutive...")
    index_data = fetch_json(f"{BASE_URL}/_next/data/{build_id}/index.json")
    if index_data:
        execs = parse_executives_from_api(index_data)
        for prop in execs:
            if prop.id not in seen_ids:
                print(f"  ✓ NEW (from index): {prop.title}")
                seen_ids.add(prop.id)
                new_proposals.append(prop)
            else:
                print(f"  - already seen: {prop.title}")
    
    # Source 2: Check dedicated executive.json
    if not new_proposals:
        print("\n[Source 2] Checking executive.json...")
        exec_data = fetch_json(f"{BASE_URL}/_next/data/{build_id}/executive.json")
        if exec_data:
            execs = parse_executives_from_api(exec_data)
            for prop in execs:
                if prop.id not in seen_ids:
                    print(f"  ✓ NEW (from exec JSON): {prop.title}")
                    seen_ids.add(prop.id)
                    new_proposals.append(prop)
                else:
                    print(f"  - already seen: {prop.title}")
    
    # Source 3: HTML fallback — always parse /executive page directly
    print("\n[Source 3] Checking /executive HTML fallback...")
    exec_html = fetch_page(f"{BASE_URL}/executive")
    if exec_html:
        execs = parse_executives_from_html(exec_html)
        for prop in execs:
            if prop.id not in seen_ids:
                print(f"  ✓ NEW (from HTML): {prop.title}")
                seen_ids.add(prop.id)
                new_proposals.append(prop)
            else:
                print(f"  - already seen: {prop.title}")
    
    if new_proposals:
        save_seen(seen_ids)
    
    return new_proposals


def check_staking_rates() -> Tuple[List[StakingRate], str, Dict]:
    """
    Check for staking rate changes AND build hourly summary.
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
        
        current_apy_pct = current_apy
        apy_change_pct_abs = apy_change
        
        # Summary line
        asset_emojis = {"USDS": "💵", "SKY": "🪙", "SPK": "✨"}
        emoji = asset_emojis.get(reward_token, "💰")
        
        summary_lines.append(f"{emoji} <b>{reward_token}</b>: {current_apy_pct:.2f}% APY")
        summary_lines.append(f"   📊 {total_staked:,.0f} lsSKY | 👥 {depositors:,}")
        
        # Check for significant change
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


def check_polls() -> List[Proposal]:
    """Check for new governance polls."""
    seen_ids = load_seen()
    new_proposals = []
    
    print("\nFetching build ID...")
    build_id = get_build_id()
    if not build_id:
        print("WARNING: Could not get build ID, using fallback...")
        build_id = "7op1Yvch9skVrol9lkP0B"
    
    print(f"Build ID: {build_id}")
    
    print("\nChecking polls via API...")
    poll_data = fetch_json(f"{BASE_URL}/_next/data/{build_id}/polling.json")
    if poll_data:
        polls = parse_polls_from_api(poll_data)
        for prop in polls:
            if prop.id not in seen_ids:
                print(f"  ✓ NEW POLL: {prop.title} (ID: {prop.poll_id})")
                seen_ids.add(prop.id)
                new_proposals.append(prop)
            else:
                print(f"  - already seen poll: {prop.title}")
    else:
        print("  ✗ Failed to fetch polls API")
    
    if new_proposals:
        save_seen(seen_ids)
    
    return new_proposals


def main():
    """Main monitoring logic."""
    print("=" * 50)
    print("Sky Governance + Staking Monitor")
    print(f"Time: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 50)
    
    all_notifications = []
    
    # Check polls
    print("\n" + "-" * 30)
    print("POLLS CHECK")
    print("-" * 30)
    new_polls = check_polls()
    all_notifications.extend(new_polls)
    
    # Check executives
    print("\n" + "-" * 30)
    print("EXECUTIVES CHECK")
    print("-" * 30)
    new_execs = check_executives()
    all_notifications.extend(new_execs)
    
    # Send governance alerts immediately
    for prop in all_notifications:
        if prop.type == "poll":
            print(f"\nSending POLL alert: {prop.title}")
        else:
            print(f"\nSending EXECUTIVE alert: {prop.title}")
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
    
    total_gov = len(all_notifications)
    total_rate = len(new_rates)
    
    if total_gov == 0 and total_rate == 0:
        print("\nNo new proposals or rate changes. Hourly summary sent.")
    
    print("\nDone!")


if __name__ == "__main__":
    main()
