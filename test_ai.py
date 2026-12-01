import ollama
r = ollama.chat(model="llama3.2:3b", messages=[{"role":"user","content":"Reply with: Python connected to NovaAI"}])
print(r["message"]["content"])
