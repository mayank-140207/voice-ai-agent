import os, re, pathlib
from functools import lru_cache
from typing import Literal, Optional, TypedDict
from pydantic import BaseModel, Field
from langchain.chat_models import init_chat_model
from langchain_community.retrievers import BM25Retriever
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt
import db

Slot = Literal["09-11", "11-13", "14-16", "16-18"]
# Safety rules are plain code so they never depend on the model
URGENT = r"burn|smok|spark|shock|gas leak|jalne|jal raha|dhua|जल|धुआ|करंट"
DNC = r"do not call|don'?t call|stop calling|call mat|phone mat|कॉल मत|फोन मत"

class Details(BaseModel):
    problem: Optional[str] = Field(None, description="appliance problem, in English")
    landmark: Optional[str] = None
    slot: Optional[Slot] = Field(None, description="only if the customer clearly asks for it")
    vague_time: bool = Field(False, description="time is uncertain, e.g. 'after lunch, maybe'")
    not_home: bool = Field(False, description="customer says they will not be available")
    other_day: bool = False
    urgent: bool = Field(False, description="safety risk")
    question: Optional[str] = Field(None, description="customer's question, translated to English")

class Answer(BaseModel):
    answerable: bool
    answer: str = ""

class State(TypedDict, total=False):
    visit_id: int
    keys: list        # key presses, one per attempt; None = no answer
    says: str         # free speech/text, Hindi or English
    key: Optional[str]
    details: dict
    unanswered: bool
    human_reason: str

@lru_cache
def llm():
    return init_chat_model(os.environ["MODEL"], temperature=0)

@lru_cache
def retriever():
    lines = pathlib.Path("faq.txt").read_text().splitlines()
    return BM25Retriever.from_texts(lines, k=3)

def say(state, text):
    print(f"  [agent -> visit {state['visit_id']}] {text}")
    db.log("transcripts", visit_id=state["visit_id"], speaker="agent", text=text)

def call_agent(state: State):
    replies = {"1": "Thank you, your visit is confirmed. A few quick details please.",
               "2": "Your visit is cancelled. Thank you.",
               "3": "Sure, let us find a new time."}
    key = None
    blocked = db.pg.execute("SELECT c.do_not_call FROM customers c JOIN visits v ON v.customer_id=c.id "
                            "WHERE v.id=%s", (state["visit_id"],)).fetchone()[0]
    if blocked:                          # never call an opted-out customer
        db.save_response(state["visit_id"], None, "blocked_do_not_call")
        return {"key": None, "says": ""}
    for k in state["keys"][:3]:          # first try + 2 retries
        say(state, "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.")
        outcome = "no_answer" if k is None else "valid" if k in replies else "wrong_key"
        db.save_response(state["visit_id"], k, outcome)
        if outcome == "valid":
            key = k
            say(state, replies[k])
            break
        if outcome == "no_answer":
            break
        say(state, "Sorry, that is not a valid option.")
    return {"key": key}

def detail_agent(state: State):
    text = state["says"]
    db.log("transcripts", visit_id=state["visit_id"], speaker="customer", text=text)
    prompt = ChatPromptTemplate.from_messages([
        ("system", "Extract repair-visit details from a Hindi, English or Hinglish reply. "
                   "Never guess; use null if not stated. Slots are 09-11, 11-13, 14-16, 16-18."),
        ("human", "{text}")])
    d = (prompt | llm().with_structured_output(Details)).invoke({"text": text})
    db.log("extractions", visit_id=state["visit_id"], data=d.model_dump())
    unanswered = False
    if d.question:                       # RAG over FAQ + price list
        context = "\n".join(x.page_content for x in retriever().invoke(d.question))
        a = llm().with_structured_output(Answer).invoke(
            f"Answer ONLY from this context. If it does not contain the exact answer, "
            f"set answerable=false. A visit fee or service price is NOT a repair cost.\n"
            f"Context:\n{context}\nQuestion: {d.question}")
        unanswered = not a.answerable
        say(state, "I don't have that information. A team member will call you."
            if unanswered else a.answer)
    return {"details": d.model_dump(), "unanswered": unanswered}

def decision_agent(state: State):
    vid, key, d = state["visit_id"], state.get("key"), state.get("details") or {}
    text = state.get("says", "")
    booked = db.current_slot(vid)
    waiting = booked is None

    def done(action, reason, human=False):
        db.log("decisions", visit_id=vid, action=action, reason=reason, sent_to_human=human)
        print(f"  [decision] visit {vid}: {action} - {reason}")
        return {"human_reason": reason if human else ""}

    def hold(reason):                    # keep any existing slot as tentative
        if booked:
            db.book(vid, booked, "tentative", reason)
        return done("human", reason, True)

    if d.get("urgent") or re.search(URGENT, text, re.I):
        say(state, "Please switch off the appliance at the mains. A person will call you now.")
        return hold("URGENT: possible safety hazard")
    if re.search(DNC, text, re.I):
        db.pg.execute("UPDATE customers SET do_not_call=TRUE WHERE id="
                      "(SELECT customer_id FROM visits WHERE id=%s)", (vid,))
        say(state, "Understood. We will not make automated calls to you again.")
        return hold("Opted out of calls; confirm visit another way")
    if key == "2":
        db.pg.execute("DELETE FROM schedule WHERE visit_id=%s", (vid,))
        return done("cancelled", "Customer pressed 2; slot freed")
    if d.get("not_home"):
        db.pg.execute("DELETE FROM schedule WHERE visit_id=%s", (vid,))
        return done("human", "Says not at home; slot freed, intent unclear", True)
    if key is None:
        if waiting:
            return done("skipped", "Waiting-list customer not reached")
        return hold("No answer or no valid key; needs a manual call")
    if d.get("vague_time"):
        return hold("Time preference is uncertain")
    if d.get("other_day"):
        return hold("Wants a different day")
    if key == "3" and not d.get("slot"):
        return hold("Reschedule without a clear slot")
    if not d.get("problem") or not d.get("landmark"):
        return hold("Problem or landmark missing")

    wanted = d.get("slot") or booked
    options = [wanted] if wanted else ["09-11", "11-13", "14-16", "16-18"]
    for slot in options:
        tech = db.book(vid, slot, "confirmed", "Customer confirmed by phone")
        if tech:
            result = done("booked", f"Confirmed; technician {tech} free at {slot}")
            if state.get("unanswered"):
                return done("human", "Booked, but question not in FAQ", True)
            return result
    say(state, "That slot is full. A team member will call with other options.")
    return hold(f"Requested slot {wanted} is full")

def human_handoff(state: State):
    note = interrupt({"visit_id": state["visit_id"], "reason": state["human_reason"]})
    db.log("decisions", visit_id=state["visit_id"], action="human_resolved", reason=note)
    return {}

def build():
    g = StateGraph(State)
    g.add_node("call", call_agent)
    g.add_node("detail", detail_agent)
    g.add_node("decision", decision_agent)
    g.add_node("human", human_handoff)
    g.add_edge(START, "call")
    g.add_conditional_edges("call",
        lambda s: "detail" if s.get("says") and s.get("key") != "2" else "decision",
        ["detail", "decision"])
    g.add_edge("detail", "decision")
    g.add_conditional_edges("decision",
        lambda s: "human" if s["human_reason"] else END, ["human", END])
    g.add_edge("human", END)
    return g.compile(checkpointer=MemorySaver())
