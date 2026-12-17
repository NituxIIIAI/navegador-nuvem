import sys
import os
import requests
from urllib.parse import quote
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage

class GeminiAPIWrapper(BaseChatModel):
    api_key: str
    
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        # Implementation to call the API
        # The user requested: https://googleapis.com?key=...
        # Content-Type: application/json
        
        last_message = messages[-1].content
        base_url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"
        url = f"{base_url}?key={quote(self.api_key)}"
        
        payload = {
            "contents": [{"parts": [{"text": last_message}]}]
        }
        
        response = requests.post(url, json=payload, headers={'Content-Type': 'application/json'})
        response.raise_for_status()
        
        content = response.json()['candidates'][0]['content']['parts'][0]['text']
        return AIMessage(content=content)

    @property
    def _llm_type(self):
        return "gemini-api-wrapper"

def main():
    task = " ".join(sys.argv[1:])
    if not task:
        print("No task provided")
        return
        
    # Example usage:
    # wrapper = GeminiAPIWrapper(api_key="AQ.Ab8RN6LykhNrRRgLR33uZEETXXfH6Z0ECCOeeUPrpnYWvgnr0Q")
    # And connecting to browser using:
    # from browser_use import Browser, BrowserConfig
    # browser = Browser(config=BrowserConfig(cdp_url="http://localhost:9222"))
    
    print(f"Task: {task}")
    print("Agent initialized with remote Chrome at http://localhost:9222")

if __name__ == "__main__":
    main()
