import os
import discord
from discord.ext import commands
from groq import Groq
import json

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")

if not DISCORD_TOKEN:
    print("WARNING: 'DISCORD_TOKEN' secret is not set.")
if not GROQ_API_KEY:
    print("WARNING: 'GROQ_API_KEY' secret is not set.")

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="*", intents=intents)

ai_client = Groq(api_key=GROQ_API_KEY)

SYSTEM_INSTRUCTION = """
You are an expert Discord embed designer. Turn the user's description into a richly formatted Discord embed as JSON.

OUTPUT RULES:
- Output ONLY a single valid JSON object. No markdown, no backticks, no explanation.
- Use Discord markdown inside string values: **bold**, *italic*, __underline__
- Use emojis generously in the title and field names
- For lists, use bullet points: "• item one\\n• item two" (use \\n for newlines inside strings)
- Field names should be short, emoji-prefixed, and bold: "🛡️ **Rule 1 — Respect Everyone**"
- Always pick a color that fits the vibe

JSON SCHEMA:
{
  "title": "short punchy title with emoji prefix",
  "description": "intro text shown at top, or null",
  "color": "#hexcolor",
  "image": "image URL or null — appears as a large banner at the bottom of the embed",
  "footer": "short footer text or null",
  "fields": [
    {
      "name": "emoji + bold field header",
      "value": "field body text with bullet points",
      "inline": false
    }
  ]
}

STYLE GUIDE:
- Rules/announcements: gold (#f5a623) or deep blue (#2f3391), numbered emoji fields, bold headers
- Welcome/info: warm green or teal, friendly tone
- Events: vibrant purple or pink, clear Date/Time/Location fields
- Warnings/alerts: red (#e74c3c) or orange, bold and concise
- Default: professional with personality, 3-8 fields for structured content

EXAMPLE:
{"title":"📋 · SERVER RULES","description":"Please read carefully. **Breaking any rule may result in punishment.**","color":"#f5a623","thumbnail":null,"image":null,"footer":"Moderation Team","fields":[{"name":"🌸 **1. Respect Everyone**","value":"• No harassment, hate speech, or discrimination.\\n• Treat all members with respect.","inline":false},{"name":"🚫 **2. No Toxicity**","value":"• No arguing, provoking, or spreading negativity.","inline":false},{"name":"🔔 **3. No Spam**","value":"• No text spam, emoji spam, ping spam, or repeating messages.","inline":false}]}
"""

STRUCTURE_INSTRUCTION = """
You are a Discord embed formatter. You are given raw messages from a Discord channel.
Your ONLY job is to take the existing text and organize it into a clean embed structure.

CRITICAL RULES — DO NOT BREAK THESE:
- DO NOT rewrite, summarize, paraphrase, or invent any content. Use the EXACT words from the messages.
- DO NOT add information that wasn't in the original messages.
- Preserve the original order of the content.
- Only change: grouping into fields, adding an emoji prefix to field names, and light Discord markdown (**bold** for headers only).
- Ignore bot command messages and empty messages.
- Pick a sensible title from the content itself (don't invent one).
- If the content is one topic, use ONE embed with multiple fields. If clearly separate topics, use up to 3 embeds.
- Always include a fitting hex color.

OUTPUT SCHEMA (output ONLY this JSON, no markdown, no explanation):
{
  "embeds": [
    {
      "title": "derived from the actual content",
      "description": "first sentence or intro line from the content, or null",
      "color": "#hexcolor",
      "image": null,
      "footer": null,
      "fields": [
        {
          "name": "emoji + section header from the content",
          "value": "exact original text for this section, formatted with • bullet points per line",
          "inline": false
        }
      ]
    }
  ]
}
"""

def ask_groq_to_structure_text(raw_text: str) -> list:
    """Uses Groq to restructure raw channel messages into polished embeds."""
    try:
        response = ai_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": STRUCTURE_INSTRUCTION},
                {"role": "user", "content": f"Here are the messages from the channel:\n\n{raw_text}"}
            ],
            temperature=0.4,
            response_format={"type": "json_object"}
        )
        data = json.loads(response.choices[0].message.content)
        return data.get("embeds", [])
    except Exception as e:
        print(f"Groq structure error: {e}")
        return []

def ask_groq_for_embed(prompt: str) -> dict:
    """Uses Groq with JSON mode to generate a guaranteed-valid embed schema."""
    try:
        response = ai_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": prompt}
            ],
            temperature=0.4,
            response_format={"type": "json_object"}
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"Groq error: {e}")
        return {}

def hex_to_color(hex_str: str) -> discord.Color:
    try:
        return discord.Color(int(hex_str.lstrip("#"), 16))
    except (ValueError, AttributeError):
        return discord.Color.blurple()

def build_embed(data: dict, attachment_url: str = None) -> discord.Embed:
    """Builds a rich discord.Embed from the AI-generated schema."""
    color = hex_to_color(data.get("color", "#5865F2"))

    embed = discord.Embed(
        title=data.get("title"),
        description=data.get("description"),
        color=color,
    )

    for field in data.get("fields", []):
        name = field.get("name", "\u200b")
        value = field.get("value", "\u200b")
        inline = field.get("inline", False)
        if name and value:
            embed.add_field(name=name, value=value, inline=inline)

    # Attached image takes priority over AI-suggested image
    if attachment_url:
        embed.set_image(url=attachment_url)
    elif data.get("image"):
        embed.set_image(url=data["image"])

    if data.get("footer"):
        embed.set_footer(text=data["footer"])

    return embed

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("Ready! Use !generate <prompt> to create embeds.")

@bot.command(name="generate")
async def generate_embed(ctx, *, prompt: str):
    """
    Generate a polished Discord embed using AI.
    Attach an image to the command to include it at the bottom of the embed.

    Usage:
      !generate server rules: respect, no spam, no NSFW, use correct channels
      !generate welcome embed for a chill gaming server, green theme
      !generate event: movie night this Saturday at 8pm, excited vibe
    """
    # Check for an attached image
    attachment_url = None
    if ctx.message.attachments:
        att = ctx.message.attachments[0]
        if att.content_type and att.content_type.startswith("image/"):
            attachment_url = att.url

    async with ctx.typing():
        data = ask_groq_for_embed(prompt)

    if not data:
        error_embed = discord.Embed(
            title="❌ Generation Failed",
            description="Something went wrong generating the embed. Please try again.",
            color=discord.Color.red()
        )
        await ctx.send(embed=error_embed)
        return

    embed = build_embed(data, attachment_url=attachment_url)
    await ctx.send(embed=embed)

@bot.command(name="embedabovetext")
async def embed_above_text(ctx):
    """
    Turns all messages above into embeds. Each message = one embed.
    Standalone image messages are merged into the embed above them.
    Usage: *embedabovetext
    """
    async with ctx.typing():
        raw_messages = []
        bot_commands = ("*generate", "*embedabovetext", "*help_embed")
        async for msg in ctx.channel.history(limit=60, before=ctx.message, oldest_first=True):
            if msg.author.bot:
                continue
            if any(msg.content.strip().lower().startswith(cmd) for cmd in bot_commands):
                continue
            raw_messages.append(msg)

        if not raw_messages:
            await ctx.send(embed=discord.Embed(
                title="❌ Nothing to embed",
                description="No messages were found above this command.",
                color=discord.Color.red()
            ))
            return

        # Build groups: (text, author_name, avatar_url, image_url)
        # If a message is image-only, merge its image into the group above
        groups = []
        for msg in raw_messages:
            text = msg.content.strip()
            image_url = None
            for att in msg.attachments:
                if att.content_type and att.content_type.startswith("image/"):
                    image_url = att.url
                    break

            is_image_only = not text and image_url is not None

            if is_image_only and groups:
                # Attach image to the previous group
                prev = groups[-1]
                groups[-1] = (prev[0], prev[1], prev[2], image_url)
            else:
                groups.append((text, msg.author.display_name, str(msg.author.display_avatar.url), image_url))

        if not groups:
            await ctx.send(embed=discord.Embed(
                title="❌ Nothing to embed",
                description="No usable content found.",
                color=discord.Color.red()
            ))
            return

        # Cycle through a palette of nice colors
        palette = [0x5865F2, 0xEB459E, 0x57F287, 0xFEE75C, 0xED4245, 0x9B59B6, 0x1ABC9C, 0xE67E22]
        embeds = []
        for i, (text, author, avatar, image_url) in enumerate(groups):
            if not text and not image_url:
                continue
            color = discord.Color(palette[i % len(palette)])
            embed = discord.Embed(description=text if text else None, color=color)
            if image_url:
                embed.set_image(url=image_url)
            embeds.append(embed)

        if not embeds:
            await ctx.send(embed=discord.Embed(
                title="❌ Nothing to embed",
                description="No usable content found.",
                color=discord.Color.red()
            ))
            return

        # Send in batches of 10 (Discord's limit per message)
        for i in range(0, len(embeds), 10):
            await ctx.send(embeds=embeds[i:i+10])

@bot.command(name="help_embed")
async def help_command(ctx):
    """Shows usage instructions."""
    embed = discord.Embed(
        title="📖 · EMBED BUILDER — HELP",
        description="Use **!generate** followed by a description of what you want. The AI designs a polished embed automatically.",
        color=discord.Color.blurple()
    )
    embed.add_field(
        name="📋 **Examples**",
        value=(
            "• `*generate server rules: respect, no spam, no NSFW`\n"
            "• `*generate welcome embed for a gaming server, green theme`\n"
            "• `*generate event: movie night Saturday 8pm, excited vibe`\n"
            "• `*generate announcement that the server is now public, gold`"
        ),
        inline=False
    )
    embed.add_field(
        name="📝 **Structure Text Above**",
        value=(
            "• Type `*embedabovetext` and the bot reads all recent messages above it,\n"
            "  then restructures them into clean, polished embeds automatically."
        ),
        inline=False
    )
    embed.add_field(
        name="🖼️ **Attaching Images**",
        value=(
            "• Attach an image to your `!generate` message and it will appear at the bottom of the embed."
        ),
        inline=False
    )
    embed.add_field(
        name="💡 **Tips**",
        value=(
            "• Mention a **color or vibe** for better results\n"
            "• List your **content points** clearly\n"
            "• Specify the **type**: rules, welcome, announcement, event, info"
        ),
        inline=False
    )
    embed.set_footer(text="Powered by Groq AI")
    await ctx.send(embed=embed)

bot.run(DISCORD_TOKEN)
