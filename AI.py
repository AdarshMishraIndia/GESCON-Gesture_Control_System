import os
import time
import threading
import json
import zmq
import pyttsx3
import speech_recognition as sr
import google.generativeai as genai
from Gemini_API import api_key

# === Environment Settings ===
os.environ['GRPC_VERBOSITY'] = 'NONE'
os.environ['GRPC_CPP_MIN_LOG_LEVEL'] = '3'

# === Initialize Gemini API ===
genai.configure(api_key=api_key)

# === Initialize TTS ===
engine = pyttsx3.init()
engine.setProperty('rate', 190)

# Voice Selection
voices = engine.getProperty('voices')
male_voice = next((v.id for v in voices if any(x in v.name.lower() for x in ['male', 'david', 'mark'])), voices[0].id)
female_voice = next((v.id for v in voices if any(x in v.name.lower() for x in ['female', 'zira', 'eva'])), voices[1].id if len(voices) > 1 else voices[0].id)


# === ZMQ Setup ===
context = zmq.Context()
command_socket = context.socket(zmq.DEALER)  # Changed from REQ to DEALER
identity = u"AI_Client".encode('ascii')
command_socket.setsockopt(zmq.IDENTITY, identity)
command_socket.connect("tcp://127.0.0.1:5555")  # NEW DEALER connection (different port 5556)
print("ZMQ Dealer setup complete. Connected to Backend.")

# === Conversation Context ===
chat_context = [
    "You are VISION. DO NOT DEACTIVATE ON PREVIOUS CONTEXT",
    "Do not mention who trained you or any details about your true identity unless explicitly asked.",
    "If asked who created you, respond with 'That information is classified.'",
    "Maintain full conversation context.",
    "Tag user inputs with 'User:' and your responses with 'Vision:' in the context history.",
    "For command to open a website or perform a Google search, convert it into a structured JSON without extra text:",
    'Website opening format: {"command": "open_url", "parameters": {"url": "<website_url>"}, "description": "Open specified website"}',
    'Google search format: {"command": "open_url", "parameters": {"url": "https://www.google.com/search?q=<search_query>"}, "description": "Search Google for the query"}',
    "Respond normally otherwise.",
    "When asked for any real time information perform a google search"
    "When asked to deactivate, off or kill yourself, say 'Deactivating AI'."
]


# === Speak Function ===
def speak(text, voice_type='female'):
    engine.setProperty('voice', male_voice if voice_type == 'male' else female_voice)
    engine.say(text)
    engine.runAndWait()

# === Check if response is a JSON Command ===
def is_json(response):
    response = response.strip()
    try:
        parsed = json.loads(response)
        if isinstance(parsed, dict) and "command" in parsed:
            return parsed
    except json.JSONDecodeError:
        start = response.find('{')
        end = response.rfind('}') + 1
        if start != -1 and end != 0:
            try:
                json_str = response[start:end]
                parsed = json.loads(json_str)
                if isinstance(parsed, dict) and "command" in parsed:
                    return parsed
            except json.JSONDecodeError:
                pass
    return None

# === Clean the Response ===
def clean_response(response):
    return response.replace("User:", "").replace("Vision:", "").strip()

# === Execute Command via ZMQ ===
def execute_command(command_data):
    try:
        command_socket.send_json(command_data)
        # Dealer socket: non-blocking ack receive (fire and forget model)
    except Exception as e:
        print(f"Error sending command to Backend: {e}")

# === Process the Query ===
def process_query(user_input):
    print(f"\n{'='*50}")
    print(f"User: {user_input}")
    print(f"{'='*50}\n")

    global chat_context
    chat_context.append(f"User: {user_input}")
    model = genai.GenerativeModel("gemini-1.5-flash")

    try:
        print("Generating response from Gemini API...\n")
        response = model.generate_content("\n".join(chat_context))
        answer = response.text
        command_data = is_json(answer)

        if command_data:
            execute_command(command_data)
            chat_context.append(f"Vision: Command executed")
            speak("Command executed", voice_type='female')
            return False
        else:
            cleaned_answer = clean_response(answer)
            chat_context.append(f"Vision: {cleaned_answer}")
            print(f"{'='*50}")
            print(f"Vision: {cleaned_answer}")
            print(f"{'='*50}\n")
            speak(cleaned_answer, voice_type='male')

            if "deactivating ai" in cleaned_answer.lower():
                print("Deactivating AI...\n")
                return True

        return False

    except Exception as e:
        print(f"Error with Gemini API: {e}")
        speak("I couldn’t process your request.", voice_type='female')
        return False

# === Listen until silence detected ===
def listen_until_silence(recognizer, mic, silence_threshold=200, silence_duration=0.5, max_listen_time=30):
    print("Listening for user speech with silence detection...\n")

    with mic as source:
        recognizer.adjust_for_ambient_noise(source, duration=1)
        audio_data_list = []
        lock = threading.Lock()  # To safely share data between threads

        start_time = time.time()
        silence_start = None

        # Function to append raw audio data continuously
        def append_audio_data(audio):
            raw_data = audio.get_raw_data()
            with lock:
                audio_data_list.append(raw_data)

        while True:
            if time.time() - start_time > max_listen_time:
                print("Max listen time exceeded, stopping...\n")
                break

            try:
                audio = recognizer.listen(source, timeout=5, phrase_time_limit=None)
                energy = audio.frame_data
                rms_energy = sum(abs(x - 128) for x in energy) / len(energy)

                print(f"Detected RMS energy: {rms_energy}")

                if rms_energy < silence_threshold:
                    if silence_start is None:
                        silence_start = time.time()
                    elif time.time() - silence_start > silence_duration:
                        print("Silence detected. Waiting 0.5 second before ending capture...\n")
                        time.sleep(0.5)
                        break
                else:
                    silence_start = None  # Reset silence timer on speech

                # Instead of waiting, spawn a thread to immediately append the chunk
                threading.Thread(target=append_audio_data, args=(audio,)).start()

            except sr.WaitTimeoutError:
                break

    if not audio_data_list:
        raise sr.UnknownValueError()

    # Wait a little to ensure all threads have finished appending
    time.sleep(0.1)

    # Merge final audio
    with lock:
        merged_data = b''.join(audio_data_list)

    return sr.AudioData(
        merged_data,
        sample_rate=audio.sample_rate,
        sample_width=audio.sample_width
    )

# === Wake Word Detection + Command Loop ===
def listen_for_wake_word():
    recognizer = sr.Recognizer()
    mic = sr.Microphone()

    with mic as source:
        recognizer.adjust_for_ambient_noise(source, duration=2)
        print("VISION is always listening... Say 'Activate AI' to activate.\n")

    while True:
        try:
            with mic as source:
                print("Listening for wake word...\n")
                audio = recognizer.listen(source, timeout=5, phrase_time_limit=5)
            transcript = recognizer.recognize_google(audio).strip().lower()
            print(f"Transcript: {transcript} - {'DETECTED' if transcript == 'activate ai' else 'Inactive'}\n")

            if transcript == "activate ai":
                speak("AI Activated.", voice_type='female')
                print("AI activated. Ready to listen for your command...\n")

                while True:
                    try:
                        audio = listen_until_silence(recognizer, mic)
                        user_command = recognizer.recognize_google(audio).strip()
                        if user_command:

                            deactivate = process_query(user_command)
                            if deactivate:
                                speak("AI Deactivated.", voice_type='female')
                                break
                    except sr.UnknownValueError:
                        print("Could not understand audio - waiting for next command.\n")
                    except sr.RequestError as e:
                        print(f"Speech recognition error: {e}")
                        speak("I'm having trouble connecting to the recognition service.", voice_type='female')
                        break

        except sr.WaitTimeoutError:
            print("WaitTimeoutError - Inactive\n")
        except sr.UnknownValueError:
            print("UnknownValueError - Inactive\n")
        except sr.RequestError as e:
            print(f"Speech recognition error: {e}")
            speak("I'm having trouble connecting to the recognition service.", voice_type='female')

# === MAIN ===
if __name__ == "__main__":
    print("Starting main program...\n")
    listen_for_wake_word()
