import os
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import sqlite3
from typing import List
import logging
import requests
import json

load_dotenv("key.env")

# Configure logging for debugging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configure API Keys
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
print("GROQ KEY LOADED:", bool(GROQ_API_KEY))

app = FastAPI(title="Expense Tracker API")

# ---------------- CORS ----------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DB = "expenses.db"

# ---------------- DATABASE ----------------
def get_db():
    return sqlite3.connect(DB, check_same_thread=False)

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            description TEXT
        )
    """)
    conn.commit()
    conn.close()
    logger.info("Database initialized")

init_db()

def get_ai_suggestions(expenses):
    """Generated AI suggestions"""
    if not expenses:
        return "No expenses found. Please add some expenses to get saving tips."

    # Check API key
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return "❌ Please set GROQ_API_KEY in your key.env file"

    # Format expenses
    expense_list = []
    total = 0
    category_totals = {}
    
    for e in expenses:
        date = e[1]
        category = e[2]
        amount = e[3]
        description = e[4]
        
        expense_list.append(f"• {date}: {category} - ${amount:.2f} ({description})")
        total += amount
        category_totals[category] = category_totals.get(category, 0) + amount
    
    expense_text = "\n".join(expense_list)
    
    # Create prompt
    prompt = f"""You are a personal finance expert. Analyze these expenses and provide:
    saving tips. and suggesh where i can save money based on importance.
    Explain in short bullet point manner, no big points. in 5-7 points only
    no other thing i want like here are saving tips and all, directly answer.
    gon't provide general saving suggestions, provide suggestions from data like
    if travel is with highest expense you should reply to that context. also a point how to save in this
---
EXPENSE DATA:
Total: ${total:.2f}
Category Breakdown: {', '.join([f'{k}: ${v:.2f}' for k, v in category_totals.items()])}

Recent Transactions:
{expense_text}
---
Keep response under 100 words, practical, and friendly."""

    try:
        print("DEBUG: Calling Groq API with Llama 3.1...")
        
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": "llama-3.1-8b-instant",  # FREE and fast
                "messages": [
                    {"role": "system", "content": "You are a helpful personal finance advisor."},
                    {"role": "user", "content": prompt}
                ],
                "max_tokens": 500,
                "temperature": 0.7
            },
            timeout=30  # 30 second timeout
        )
        
        if response.status_code == 200:
            result = response.json()
            ai_text = result["choices"][0]["message"]["content"]
            return f"🤖 **AI Financial Advisor (Llama 3.1)**:\n\n{ai_text}"
        else:
            error_msg = response.text[:200]
            print(f"Groq API Error {response.status_code}: {error_msg}")
            
            # Fallback to mock AI
            return get_mock_ai_suggestions(expenses, total, category_totals)
            
    except Exception as e:
        print(f"Groq API Exception: {e}")
        # Fallback to mock AI
        return get_mock_ai_suggestions(expenses, total, category_totals)


def get_mock_ai_suggestions(expenses, total, category_totals):
    """Fallback mock AI suggestions when API fails"""
    if not expenses:
        return "No expenses found. Please add some expenses to get saving tips."
    
    # Find highest spending category
    highest_cat = max(category_totals.items(), key=lambda x: x[1]) if category_totals else ("None", 0)
    
    mock_response = f"""🤖 **AI Financial Advisor (Offline Mode)**:

## SPENDING ANALYSIS
Your total spending is ${total:.2f} across {len(expenses)} transactions. 
The highest spending category is '{highest_cat[0]}' at ${highest_cat[1]:.2f} ({highest_cat[1]/total*100:.1f}% of total).

## TOP 3 SAVINGS RECOMMENDATIONS
1. **Review {highest_cat[0]} Expenses**: Analyze your ${highest_cat[1]:.2f} spending in this category. Look for subscriptions or recurring charges you can reduce.
2. **Weekly Expense Tracking**: Set aside 10 minutes every Sunday to review your weekly spending and adjust for the coming week.
3. **30-Day Rule**: For any non-essential purchase over $50, wait 30 days. If you still need it after a month, then consider buying.

## SMART BUDGETING SUGGESTION
Implement the "50/30/20 Rule": 
- 50% of income for needs (rent, bills, groceries)
- 30% for wants (dining, entertainment, shopping)
- 20% for savings and debt repayment

## ENCOURAGING NOTE
Every financial journey begins with awareness—you're already on the right track by monitoring your expenses!"""

    return mock_response


# ---------------- DATA MODEL ----------------
class Expense(BaseModel):
    date: str
    category: str
    amount: float = Field(gt=0, description="Amount must be positive")
    description: str = ""

# ---------------- API ENDPOINTS ----------------

@app.post("/add")
def add_expense(exp: Expense):
    """Add a new expense"""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO expenses (date, category, amount, description) VALUES (?,?,?,?)",
            (exp.date, exp.category, exp.amount, exp.description)
        )
        conn.commit()
        conn.close()
        logger.info(f"Added expense: {exp.category} - ${exp.amount}")
        return {"status": "success", "message": "Expense added successfully"}
    except Exception as e:
        logger.error(f"Error adding expense: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to add expense: {str(e)}")

@app.get("/all", response_model=List[list])
def get_expenses():
    """Get all expenses sorted by date (newest first)"""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, date, category, amount, description
        FROM expenses
        ORDER BY date DESC
    """)
    data = cur.fetchall()
    conn.close()
    return data

@app.get("/total")
def total_expense():
    """Get total of all expenses"""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT IFNULL(SUM(amount), 0) FROM expenses")
    total = cur.fetchone()[0]
    conn.close()
    return {"total_expense": total}

@app.get("/category-summary")
def category_summary():
    """Get summary of expenses by category"""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT category, SUM(amount) as total
        FROM expenses
        GROUP BY category
        ORDER BY total DESC
    """)
    data = cur.fetchall()
    conn.close()
    return data

@app.get("/recent/{limit}")
def recent_expenses(limit: int = 10):
    """Get recent expenses with limit"""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, date, category, amount, description
        FROM expenses
        ORDER BY date DESC
        LIMIT ?
    """, (limit,))
    data = cur.fetchall()
    conn.close()
    return data

@app.get("/ai-suggestions")
def ai_suggestions():
    """Get AI-generated saving suggestions"""
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, date, category, amount, description
        FROM expenses
        ORDER BY date DESC
        LIMIT 50
    """)
    expenses = cur.fetchall()
    conn.close()
    
    logger.info(f"Generating suggestions for {len(expenses)} expenses")
    advice = get_ai_suggestions(expenses)
    return {"ai_suggestions": advice}

@app.get("/test-groq")
def test_groq():
    """Test endpoint to verify Groq API connectivity"""
    api_key = os.getenv("GROQ_API_KEY")
    
    if not api_key:
        return {
            "status": "error", 
            "message": "GROQ_API_KEY environment variable not set",
            "suggestion": "Get a free key from https://console.groq.com and add to key.env"
        }
    
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": "llama-3.1-8b-instant",
                "messages": [{"role": "user", "content": "Say 'Groq is working' if you can read this."}],
                "max_tokens": 20
            }
        )
        
        if response.status_code == 200:
            result = response.json()
            return {
                "status": "success",
                "message": "Groq API is working correctly!",
                "response": result["choices"][0]["message"]["content"],
                "model": "llama-3.1-8b-instant"
            }
        else:
            return {
                "status": "error",
                "message": f"Groq API returned status {response.status_code}",
                "response": response.text[:200]
            }
            
    except Exception as e:
        return {
            "status": "error",
            "message": f"Groq API connection failed",
            "error": str(e),
            "error_type": type(e).__name__,
            "api_key_set": bool(api_key)
        }

@app.delete("/delete/{expense_id}")
def delete_expense(expense_id: int):
    """Delete an expense by ID"""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        affected_rows = cur.rowcount
        conn.commit()
        conn.close()
        
        if affected_rows == 0:
            raise HTTPException(status_code=404, detail=f"Expense with ID {expense_id} not found")
        
        logger.info(f"Deleted expense ID: {expense_id}")
        return {"status": "success", "message": f"Expense {expense_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting expense: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to delete expense: {str(e)}")

@app.get("/health")
def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "Expense Tracker API",
        "database": "SQLite",
        "ai_provider": "Groq (Llama 3.1)",
        "ai_enabled": bool(GROQ_API_KEY)
    }

if __name__ == "__main__":
    import uvicorn
    logger.info("Starting Expense Tracker API with Groq AI...")
    uvicorn.run(app, host="0.0.0.0", port=8000)