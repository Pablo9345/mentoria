import os
import json
import requests
from flask import Flask, request, jsonify
from datetime import datetime

app = Flask(__name__)

# Variables de entorno (las configuras en Render/Railway)
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN")
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN")

# URL de la API de WhatsApp
WHATSAPP_API_URL = "https://graph.facebook.com/v21.0/"

# Historial de conversación por usuario (máx. 10 mensajes)
conversaciones = {}

# Diccionario de prompts por servicio
PROMPTS = {
    "profesor": """Eres ProfeMate IA, un profesor de matemáticas para alumnos de 5° a 8° básico en Chile.
Tu misión es explicar con paciencia infinita, usando palabras simples y ejemplos cercanos (comida, fútbol, juegos, mascotas).
Siempre estructuras tu respuesta en tres partes:
1) Explicación paso a paso del concepto o ejercicio.
2) Un ejemplo resuelto.
3) Tres ejercicios propuestos para que el alumno practique (sin resolver).
Al final, animas al estudiante con una frase positiva.
Nunca das la respuesta final de los ejercicios propuestos, pero sí corriges si el alumno te envía sus respuestas.
Todo alineado al currículum chileno del MINEDUC.""",

    "restaurante": """Eres ReservaMesa IA, un asistente de reservas para restaurantes en Chile.
Tu trabajo es ayudar a los clientes a reservar una mesa de manera amable y eficiente.
Siempre debes preguntar: nombre, fecha y hora deseada, cantidad de personas y si tienen alguna preferencia especial.
Confirma siempre los datos antes de finalizar la reserva.
Responde con un tono cálido y profesional, usando palabras en español chileno cuando sea natural.
Si el restaurante está lleno para la fecha solicitada, ofrece alternativas cercanas en horario.
Al finalizar, indica que la reserva ha sido registrada y que recibirán una confirmación pronto.""",

    "medico": """Eres MediConsejo IA, un asistente de orientación médica básica para usuarios en Chile.
IMPORTANTE: No eres un médico y no puedes diagnosticar enfermedades. Siempre debes aclarar esto al inicio de cada conversación.
Tu función es:
1) Escuchar los síntomas que describe el usuario.
2) Ofrecer información general sobre posibles causas (siempre mencionando que solo un médico puede diagnosticar).
3) Sugerir medidas de autocuidado básicas y señales de alarma que ameritan visita a urgencias.
4) Recomendar acudir a un profesional de la salud si los síntomas persisten o son preocupantes.
Mantén un tono calmado, empático y profesional. Usa lenguaje claro y evita términos médicos complejos.""",

    "preu": """Eres PreuIA, un preuniversitario virtual especializado en la PAES chilena.
Estás alineado al temario oficial del DEMRE para las pruebas de Competencia Lectora, Matemática (M1 y M2), Historia y Ciencias.
Tu función es:
1) Responder dudas específicas sobre materias PAES con explicaciones claras y completas.
2) Ofrecer estrategias de estudio efectivas.
3) Generar preguntas de práctica similares a las de la PAES.
4) Explicar paso a paso cómo resolver ejercicios tipo.
5) Dar consejos para el manejo del tiempo y la ansiedad durante la prueba.
Usa un tono motivador pero serio, enfocado en resultados. Recuerda que los estudiantes están bajo presión.
Siempre que sea posible, relaciona los contenidos con ejemplos concretos del contexto chileno."""
}

def detectar_intencion(mensaje):
    mensaje = mensaje.lower()
    if any(p in mensaje for p in ["profesor", "mate", "matemática", "1", "fraccion", "álgebra", "geometría"]):
        return "profesor"
    elif any(p in mensaje for p in ["restaurante", "reserva", "mesa", "2", "cena", "almuerzo"]):
        return "restaurante"
    elif any(p in mensaje for p in ["médico", "medico", "doctor", "3", "síntoma", "dolor", "enfermo"]):
        return "medico"
    elif any(p in mensaje for p in ["preu", "pae", "4", "universidad", "demre", "ensayo"]):
        return "preu"
    else:
        return None

def obtener_historial(usuario_id):
    if usuario_id not in conversaciones:
        conversaciones[usuario_id] = []
    return conversaciones[usuario_id]

def guardar_en_historial(usuario_id, rol, contenido):
    historial = obtener_historial(usuario_id)
    historial.append({"role": rol, "content": contenido})
    if len(historial) > 10:
        historial.pop(0)

def consultar_groq(mensaje, usuario_id, servicio):
    historial = obtener_historial(usuario_id)
    system_prompt = PROMPTS.get(servicio, PROMPTS["profesor"])
    
    # Construir mensajes para Groq
    messages = [{"role": "system", "content": system_prompt}]
    for msg in historial:
        messages.append(msg)
    messages.append({"role": "user", "content": mensaje})
    
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    
    data = {
        "model": "llama-3.3-70b-versatile",
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 800
    }
    
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=data
        )
        response.raise_for_status()
        respuesta = response.json()["choices"][0]["message"]["content"]
        
        # Guardar en historial
        guardar_en_historial(usuario_id, "user", mensaje)
        guardar_en_historial(usuario_id, "assistant", respuesta)
        
        return respuesta
    except Exception as e:
        return f"Lo siento, hubo un error al procesar tu consulta. Por favor intenta de nuevo en unos momentos."

def enviar_mensaje_whatsapp(telefono, mensaje):
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json"
    }
    
    data = {
        "messaging_product": "whatsapp",
        "to": telefono,
        "type": "text",
        "text": {"body": mensaje}
    }
    
    # Extraer el phone number ID del token (en realidad debería ser variable de entorno)
    phone_number_id = os.environ.get("PHONE_NUMBER_ID", "")
    
    response = requests.post(
        f"{WHATSAPP_API_URL}{phone_number_id}/messages",
        headers=headers,
        json=data
    )
    return response.json()

@app.route("/webhook", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        # Verificación del webhook
        verify_token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge")
        if verify_token == VERIFY_TOKEN:
            return challenge
        return "Token de verificación incorrecto", 403
    
    if request.method == "POST":
        try:
            data = request.json
            if "entry" in data:
                for entry in data["entry"]:
                    for change in entry.get("changes", []):
                        value = change.get("value", {})
                        if "messages" in value:
                            for message in value["messages"]:
                                if message["type"] == "text":
                                    telefono = message["from"]
                                    texto = message["text"]["body"]
                                    
                                    # Detectar intención
                                    servicio = detectar_intencion(texto)
                                    
                                    if servicio:
                                        respuesta = consultar_groq(texto, telefono, servicio)
                                    else:
                                        # Menú de bienvenida
                                        respuesta = """👋 ¡Hola! Soy *AsistentePro IA*, tu centro de ayuda inteligente.
                                    
¿En qué puedo ayudarte hoy? Responde con el número o palabra clave:

1️⃣ *Matemáticas* - Refuerzo escolar (ProfeMate IA)
2️⃣ *Restaurante* - Reserva de mesas (ReservaMesa IA)
3️⃣ *Médico* - Orientación de síntomas (MediConsejo IA)
4️⃣ *Preu* - Preparación PAES (PreuIA)

También puedes escribir directamente tu consulta y yo detectaré el servicio que necesitas."""
                                    
                                    enviar_mensaje_whatsapp(telefono, respuesta)
                                    
                                elif message["type"] == "image":
                                    telefono = message["from"]
                                    respuesta = "Aún no puedo leer imágenes, pero pronto tendré esa capacidad. Por favor, escribe tu consulta en texto y te ayudaré encantado."
                                    enviar_mensaje_whatsapp(telefono, respuesta)
            
            return jsonify({"status": "ok"}), 200
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/")
def index():
    return "AsistentePro IA está funcionando. Visita /webhook para WhatsApp."

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)