import os
import uuid
from datetime import datetime, timezone
from collections import defaultdict
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app)

bot_father_auth_token = "BOTFATHER_SECRET_TOKEN_HERE"

# In-memory storage for conversations
# Structure: { conversation_id: {
#   "id": "conversation_id",
#   "name": "Conversation Name",
#   "messages": [ {id, senderId, content, timestamp, ...} ]
# } }
conversations = {}
users = {}  # user_id -> {userId, nickname, description, authToken, createdAt, updatedAt}

# Generate unique conversation IDs
def generate_conversation_id():
    """Generate a unique conversation ID based on participants."""
    return str(uuid.uuid4())[:8]  # Short ID for practical use


def now_utc():
    return datetime.now(timezone.utc)


def parse_iso_datetime(s):
    """Parse an ISO 8601 datetime string (with or without timezone)."""
    from dateutil import parser as dp
    return dp.parse(s)


def get_conversation_title(c):
    topic = c.get("name", "")
    if topic == "":
        for participantId in c["participants"]:
            if topic != "":
                topic += ", "
            topic += users[participantId].get("nickname")
    return topic


def init_bot_father():
    bot_id = 'botFather'
    bot = {
        "userId": bot_id,
        "nickname": "BotFather",
        "description": "Most general bot in this chat",
        "authToken": bot_father_auth_token,
        "registeredAt": now_utc().isoformat(),
        "updatedAt": now_utc().isoformat(),
    }
    users[bot_id] = bot


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/api/healthz", methods=["GET"])
def health_check():
    return jsonify({"status": "ok"})


@app.route("/api/getConversations", methods=["GET"])
def get_conversations():
    """
    Retrieve all active conversations.
    
    Query params:
      - userId (str, optional): Filter conversations by user
      - authToken (str, optional): User authentication key (like a password)
      - includeEmpty (bool, optional): Include conversations with no messages
    """

    user_id = request.args.get("userId", "")
    auth_token = request.args.get("authToken", "")

    if not user_id:
        return jsonify({
            "error_code": 301,
            "error_message": "Field 'userId' not provided."
        })
    
    if not user_id in users:
        return jsonify({
            "error_code": 302,
            "error_message": "User with provided 'userId' not found."
        })

    if users[user_id].get('authToken') != auth_token:
        return jsonify({
            "error_code": 303,
            "error_message": "Provided 'authToken' is invalid."
        })

    include_empty = request.args.get("includeEmpty", "false").lower() in ("true", "1", "yes")
    
    conversation_list = []
    
    for conv_id, conv in conversations.items():
        # Include if it has messages or includeEmpty is true
        if conv["messages"] or include_empty:
            if not user_id or user_id in conv.get("participants"):
                # Include last message preview
                last_message = conv["messages"][-1] if conv["messages"] else None
                conversation_list.append({
                    "conversationId": conv_id,
                    "name": get_conversation_title(conv),
                    "lastMessage": last_message["content"][:50] + "..." if last_message else None,
                    "lastMessageTimestamp": last_message["timestamp"] if last_message else None,
                    "messageCount": len(conv["messages"]),
                    "createdAt": conv["createdAt"].isoformat(),
                    "updatedAt": conv["updatedAt"].isoformat(),
                })
    
    return jsonify({
        "conversations": conversation_list,
        "count": len(conversation_list)
    })


@app.route("/api/createConversation", methods=["POST"])
def create_conversation():
    """
    Create a new conversation with a user.
    
    Body (JSON):
      - senderId (str, required): The current user
      - recipientId (str, required): The user to converse with
      - topic (str, optional): Topic/name of the conversation
    """
    data = request.get_json(silent=True) or {}
    sender_id = data.get("senderId")
    recipient_id = data.get("recipientId")
    topic = data.get("topic", "")
    
    if not sender_id or not isinstance(sender_id, str):
        return jsonify({"error": "senderId is required and must be a string"}), 400

    if not recipient_id or not isinstance(recipient_id, str):
        return jsonify({"error": "userId is required and must be a string"}), 400
    
    # Check if current user exists
    if sender_id not in users:
        return jsonify({"error": f"User '{sender_id}' not found"}), 404

    # Check if recipient user exists
    if recipient_id not in users:
        return jsonify({"error": f"User '{recipient_id}' not found"}), 404

    # Check if conversation already exists
    for conv_id, conv in conversations.items():
        if len(conv["participants"]) == 2 and sender_id in conv["participants"] and recipient_id in conv["participants"]:
            return jsonify({
                "error": f"Conversation with user '{recipient_id}' already exists",
                "conversationId": conv_id
            }), 409
    
    # Create new conversation
    conv_id = generate_conversation_id()
    conversation = {
        "id": conv_id,
        "name": topic,
        "participants": [sender_id, recipient_id],
        "messages": [],
        "createdAt": now_utc(),
        "updatedAt": now_utc(),
    }
    
    conversations[conv_id] = conversation
    
    return jsonify({
        "conversation": conversation,
        "conversationId": conv_id,
        "created": True
    }), 201


@app.route("/api/deleteConversation", methods=["POST"])
def delete_conversation():
    """
    Delete a conversation.
    
    Body (JSON):
      - conversationId (str, required): ID of conversation to delete
    """
    data = request.get_json(silent=True) or {}
    conv_id = data.get("conversationId")
    
    if not conv_id or not isinstance(conv_id, str):
        return jsonify({"error": "conversationId is required and must be a string"}), 400
    
    if conv_id not in conversations:
        return jsonify({"error": f"Conversation '{conv_id}' not found"}), 404
    
    del conversations[conv_id]
    
    return jsonify({"deleted": True, "conversationId": conv_id})


@app.route("/api/getConversation", methods=["GET"])
def get_conversation():
    """
    Get a specific conversation by ID.
    
    Query params:
      - conversationId (str, required): ID of conversation to retrieve
    """
    conv_id = request.args.get("conversationId")
    
    if not conv_id or not isinstance(conv_id, str):
        return jsonify({"error": "conversationId is required"}), 400
    
    if conv_id not in conversations:
        return jsonify({"error": f"Conversation '{conv_id}' not found"}), 404
    
    conversation = conversations[conv_id]
    
    # Calculate last message info
    last_message = conversation["messages"][-1] if conversation["messages"] else None
    
    return jsonify({
        "conversation": {
            "conversationId": conv_id,
            "name": get_conversation_title(conversation),
            "messageCount": len(conversation["messages"]),
            "createdAt": conversation["createdAt"].isoformat(),
            "updatedAt": conversation["updatedAt"].isoformat(),
        },
        "lastMessage": last_message,
        "lastMessageTimestamp": last_message["timestamp"] if last_message else None,
    })


@app.route("/api/updateConversation", methods=["POST"])
def update_conversation():
    """
    Update a conversation (e.g., rename it).
    
    Body (JSON):
      - conversationId (str, required): ID of conversation to update
      - name (str, optional): New name/topic
    """
    data = request.get_json(silent=True) or {}
    conv_id = data.get("conversationId")
    name = data.get("name")
    
    if not conv_id or not isinstance(conv_id, str):
        return jsonify({"error": "conversationId is required"}), 400
    
    if conv_id not in conversations:
        return jsonify({"error": f"Conversation '{conv_id}' not found"}), 404
    
    if name is not None:
        conversations[conv_id]["name"] = name
    
    conversations[conv_id]["updatedAt"] = now_utc()
    
    return jsonify({
        "conversation": conversations[conv_id],
        "updatedAt": conversations[conv_id]["updatedAt"].isoformat()
    })


@app.route("/api/getMessages", methods=["GET"])
def get_messages():
    """
    Get messages for a specific conversation.
    
    Query params:
      - conversationId (str, required): ID of conversation
    """
    conv_id = request.args.get("conversationId")
    
    if not conv_id or not isinstance(conv_id, str):
        return jsonify({"error": "conversationId is required"}), 400
    
    if conv_id not in conversations:
        return jsonify({"error": f"Conversation '{conv_id}' not found"}), 404
    
    conversation = conversations[conv_id]
    messages = conversation["messages"]

    since_string = request.args.get("since")
    if since_string:
        since = parse_iso_datetime(since_string.replace("%2B", "+").replace(" ", "+")).replace(tzinfo=timezone.utc)
        messages = [m for m in messages if parse_iso_datetime(m["timestamp"]).timestamp() > since.timestamp()]
    for m in messages:
        m["senderNickname"] = users[m.get("senderId")].get("nickname")

    return jsonify({
        "conversationId": conv_id,
        "messages": messages,
        "count": len(messages),
        "hasMore": False,
    })


@app.route("/api/sendMessage", methods=["POST"])
def send_message():
    """
    Send a message in a conversation.
    
    Body (JSON):
      - senderId (str, required): ID of the sender
      - content (str, required): Message content
      - conversationId (str, optional): Explicit conversation ID (if known)
      - recipientId (str, optional): Recipient user ID (when new conversation)
    """
    data = request.get_json(silent=True) or {}
    sender_id = data.get("senderId")
    content = data.get("content")
    recipient_id = data.get("recipientId")
    conv_id = data.get("conversationId")
    
    # Validation
    if not sender_id or not isinstance(sender_id, str):
        return jsonify({"error": "senderId is required"}), 400
    
    if not content or not isinstance(content, str):
        return jsonify({"error": "content is required"}), 400
    
    # Determine conversation
    if conv_id and conv_id in conversations:
        conversation = conversations[conv_id]
    elif recipient_id:
        # Create conversation if doesn't exist
        if recipient_id not in users:
            return jsonify({"error": f"User '{recipient_id}' not found"}), 404
        
        # Generate conversation ID based on participants
        conv_id = generate_conversation_id()
        
        conversation = {
            "id": conv_id,
            "name": f"Conversation between {sender_id} and {recipient_id}" if recipient_id else f"Conversation with {users[recipient_id].get('name', recipient_id)}",
            "messages": [],
            "createdAt": now_utc(),
            "updatedAt": now_utc(),
        }
        conversations[conv_id] = conversation
        
        # Register participants
        if "participants" not in conversation:
            conversation["participants"] = [sender_id]
        conversation["participants"].append(recipient_id)
        
    elif not recipient_id:
        return jsonify({"error": "Either conversationId or recipientId must be provided"}), 400
    
    # Check if conversation exists
    if not conv_id or conv_id not in conversations:
        return jsonify({"error": "Conversation not found"}), 404
    
    conversation = conversations[conv_id]
    
    # Add message
    message = {
        "id": str(uuid.uuid4())[:12],
        "senderId": sender_id,
        "senderNickname": users[sender_id].get("nickname"),
        "content": content,
        "timestamp": now_utc().isoformat(),
    }
    conversation["messages"].append(message)
    conversation["updatedAt"] = now_utc()
    
    return jsonify({
        "message": message,
        "conversationId": conv_id,
        "timestamp": message["timestamp"]
    }), 201


@app.route("/api/bots", methods=["POST"])
def create_bot():
    """Create a new bot."""
    data = request.get_json(silent=True) or {}
    bot_id = data.get("botId")
    name = data.get("name")
    description = data.get("description", "")
    
    if not name or not isinstance(name, str):
        return jsonify({"error": "name is required and must be a string"}), 400

    if bot_id in users:
        users[bot_id].update({
            "nickname": name,
            "description": description,
            "updatedAt": now_utc().isoformat(),
        })
        return jsonify({"bot": users[bot_id], "updated": True})
    
    auth_token = str(uuid.uuid4())[:12]

    bot = {
        "userId": bot_id,
        "nickname": name,
        "description": description,
        "authToken": auth_token,
        "registeredAt": now_utc().isoformat(),
        "updatedAt": now_utc().isoformat(),
    }
    users[bot_id] = bot

    return jsonify({"bot": bot, "updated": False}), 201


@app.route("/api/bots", methods=["GET"])
def list_bots():
    """List all registered bots."""
    bots = list([v for v in users.values() if v.get("authToken", "") != ""])
    return jsonify({"bots": bots, "count": len(bots)})


@app.route("/api/user", methods=["GET"])
def get_user():
    """Get user info by userId."""
    user_id = request.args.get("userId")
    if not user_id or not isinstance(user_id, str):
        return jsonify({"error": "userId is required"}), 400
    user = users.get(user_id)
    return jsonify({"user": user})


@app.route("/api/user", methods=["POST"])
def set_user():
    """Create or update a user's nickname."""
    data = request.get_json(silent=True) or {}
    user_id = data.get("userId")
    nickname = data.get("nickname")
    if not user_id or not isinstance(user_id, str):
        return jsonify({"error": "userId is required"}), 400
    if not nickname or not isinstance(nickname, str):
        return jsonify({"error": "nickname is required"}), 400
    nickname = nickname.strip()[:32]
    if user_id not in users:
        users[user_id] = {
            "userId": user_id,
            "nickname": nickname,
            "description": "",
            "authToken": "",
            "registeredAt": now_utc().isoformat(),
            "updatedAt": now_utc().isoformat(),
        }
    else:
        users[user_id]["nickname"] = nickname
    return jsonify({"user": users[user_id]})


if __name__ == "__main__":
    init_bot_father()
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
