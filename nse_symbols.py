import os
import csv
import requests
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from difflib import get_close_matches
import pandas as pd

# Constants
NSE_LISTED_COMPANIES_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
CACHE_DIR = "data"
CACHE_FILE = os.path.join(CACHE_DIR, "nse_listed_companies.csv")
CACHE_EXPIRY_DAYS = 7

class NSESymbols:
    def __init__(self):
        self.symbols_data = {}
        self.symbol_to_company = {}
        self.company_to_symbol = {}
        self._load_symbols()

    def _download_latest_symbols(self) -> str:
        """Download the latest list of NSE listed companies"""
        os.makedirs(CACHE_DIR, exist_ok=True)
        
        try:
            response = requests.get(NSE_LISTED_COMPANIES_URL, timeout=10)
            response.raise_for_status()
            
            with open(CACHE_FILE, 'wb') as f:
                f.write(response.content)
                
            return CACHE_FILE
        except Exception as e:
            print(f"Error downloading NSE symbols: {e}")
            if os.path.exists(CACHE_FILE):
                print("Using cached symbols file")
                return CACHE_FILE
            raise

    def _is_cache_valid(self) -> bool:
        """Check if cache is still valid"""
        if not os.path.exists(CACHE_FILE):
            return False
            
        file_time = datetime.fromtimestamp(os.path.getmtime(CACHE_FILE))
        return (datetime.now() - file_time) < timedelta(days=CACHE_EXPIRY_DAYS)

    def _load_symbols(self):
        """Load symbols from cache or download fresh if needed"""
        if not self._is_cache_valid():
            try:
                self._download_latest_symbols()
            except Exception as e:
                if not os.path.exists(CACHE_FILE):
                    raise RuntimeError("Could not download NSE symbols and no cache available")
                print(f"Using cached symbols due to error: {e}")
        
        # Load symbols from CSV
        try:
            df = pd.read_csv(CACHE_FILE)
            # Standardize column names
            df.columns = [col.strip().upper() for col in df.columns]
            
            # Create mappings
            for _, row in df.iterrows():
                symbol = row['SYMBOL'].strip().upper()
                company = row['NAME OF COMPANY'].strip().upper()
                
                self.symbols_data[symbol] = row.to_dict()
                self.symbol_to_company[symbol] = company
                self.company_to_symbol[company] = symbol
                
                # Also add common variations
                if ' ' in company:
                    # Add version without spaces
                    self.company_to_symbol[company.replace(' ', '')] = symbol
                    # Add version with LIMITED/LTD
                    if 'LIMITED' in company:
                        self.company_to_symbol[company.replace('LIMITED', 'LTD')] = symbol
                    elif 'LTD' in company:
                        self.company_to_symbol[company.replace('LTD', 'LIMITED')] = symbol
                        
        except Exception as e:
            raise RuntimeError(f"Error loading NSE symbols: {e}")

    def is_valid_symbol(self, symbol: str) -> bool:
        """Check if a symbol is valid"""
        return symbol.upper() in self.symbols_data

    def get_company_name(self, symbol: str) -> Optional[str]:
        """Get company name for a symbol"""
        return self.symbol_to_symbol.get(symbol.upper())

    def find_similar_symbols(self, query: str, n: int = 5, threshold: float = 0.6) -> List[Dict]:
        """Find similar symbols using fuzzy matching"""
        query = query.upper().strip()
        
        # Try exact match first
        if query in self.symbol_to_company:
            return [{
                'symbol': query,
                'company': self.symbol_to_company[query],
                'score': 1.0
            }]
            
        # Try company name match
        if query in self.company_to_symbol:
            symbol = self.company_to_symbol[query]
            return [{
                'symbol': symbol,
                'company': self.symbol_to_company[symbol],
                'score': 1.0
            }]
        
        # Try fuzzy matching on symbols
        symbol_matches = get_close_matches(
            query, 
            self.symbol_to_company.keys(), 
            n=n, 
            cutoff=threshold
        )
        
        # Try fuzzy matching on company names if needed
        if len(symbol_matches) < n:
            company_matches = get_close_matches(
                query,
                self.company_to_symbol.keys(),
                n=n,
                cutoff=threshold
            )
            for company in company_matches:
                symbol = self.company_to_symbol[company]
                if symbol not in symbol_matches:
                    symbol_matches.append(symbol)
        
        # Prepare results
        results = []
        for symbol in symbol_matches[:n]:
            results.append({
                'symbol': symbol,
                'company': self.symbol_to_company[symbol],
                'score': self._calculate_similarity(query, symbol, self.symbol_to_company[symbol])
            })
        
        # Sort by score (highest first)
        results.sort(key=lambda x: x['score'], reverse=True)
        return results
    
    def _calculate_similarity(self, query: str, symbol: str, company: str) -> float:
        """Calculate similarity score between query and symbol/company"""
        from difflib import SequenceMatcher
        
        # Check symbol match
        symbol_score = SequenceMatcher(None, query, symbol).ratio()
        
        # Check company name match
        company_score = SequenceMatcher(None, query, company).ratio()
        
        # Return the higher score
        return max(symbol_score, company_score)

# Singleton instance
nse_symbols = NSESymbols()

def get_nse_symbol(user_input: str) -> Tuple[Optional[str], str]:
    """
    Get NSE symbol from user input with fuzzy matching
    
    Args:
        user_input: User's input (symbol or company name)
        
    Returns:
        Tuple of (symbol, message)
    """
    user_input = user_input.upper().strip()
    
    # Check for direct match
    if nse_symbols.is_valid_symbol(user_input):
        return user_input, ""
    
    # Try to find similar symbols
    similar = nse_symbols.find_similar_symbols(user_input, n=3)
    
    if not similar:
        return None, f"No matching NSE symbol found for '{user_input}'"
    
    # If we have a good match, return it
    if similar[0]['score'] > 0.8:
        return similar[0]['symbol'], ""
    
    # Otherwise, return suggestions
    suggestions = [
        f"{s['symbol']} ({s['company']})" 
        for s in similar
    ]
    
    return None, f"Did you mean: {', '.join(suggestions)}?"
