"""SSE events for a chat turn. Tool events are live; final answer is chunked after validation."""
import json
import queue
import threading
from .cart import CartError

def encode_event(name:str,data:dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data,ensure_ascii=False)}\n\n"

def chat_events(agent,user,request):
    events=queue.Queue()
    def emit(name,data):
        events.put((name,data))
    def work():
        try:
            reply=agent.chat(user,request,on_event=emit)
            # The intent planner is not a token-streaming LLM. Stream the verified final text
            # in small segments without ever displaying an unverified placement claim.
            for i in range(0,len(reply.text),48):
                emit("delta",{"text":reply.text[i:i+48]})
            emit("done",reply.model_dump(mode="json"))
        except CartError as exc:
            emit("error",{"code":exc.code,"message":exc.message})
        except Exception:
            emit("error",{"code":"chat_failed","message":"Chat failed. Check your cart or order history before retrying."})
        finally:
            events.put(None)
    threading.Thread(target=work,daemon=True,name="genie-chat").start()
    yield encode_event("start",{"status":"processing"})
    while True:
        try:
            event=events.get(timeout=10)
        except queue.Empty:
            yield ": heartbeat\n\n"
            continue
        if event is None:
            break
        yield encode_event(*event)
