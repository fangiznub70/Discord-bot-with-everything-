import os
import discord
from discord.ext import commands
from discord import app_commands
import aiohttp
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
WEBSITE_URL = os.getenv("WEBSITE_URL", "https://yoursite.com")
BOT_API_KEY = os.getenv("BOT_API_KEY")          # shared secret for bot→backend calls
FREE_MESSAGES = int(os.getenv("FREE_MESSAGES", "5"))

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)
tree = bot.tree


# ─── helpers ──────────────────────────────────────────────────────────────────

async def call_backend(endpoint: str, payload: dict) -> dict:
    headers = {"X-Bot-API-Key": BOT_API_KEY, "Content-Type": "application/json"}
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{BACKEND_URL}/api/{endpoint}/",
            json=payload,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=60),
        ) as resp:
            return await resp.json()


def credits_embed(user: discord.User, credits_left: int) -> discord.Embed:
    embed = discord.Embed(
        title="⚠️ Credits exhausted",
        description=(
            f"Hey {user.mention}, you've used all your free messages.\n\n"
            f"**Get more credits to continue chatting:**\n"
            f"👉 [{WEBSITE_URL}/plans]({WEBSITE_URL}/plans)\n\n"
            f"Plans start at just ₹99 / $1.99 per month."
        ),
        color=discord.Color.orange(),
    )
    embed.set_footer(text="Credits reset monthly on paid plans.")
    return embed


def error_embed(message: str) -> discord.Embed:
    return discord.Embed(title="Error", description=message, color=discord.Color.red())


# ─── slash commands ────────────────────────────────────────────────────────────

@tree.command(name="ask", description="Ask the AI assistant a question")
@app_commands.describe(question="Your question for the AI")
async def ask(interaction: discord.Interaction, question: str):
    await interaction.response.defer(thinking=True)

    discord_id = str(interaction.user.id)
    username   = str(interaction.user)

    result = await call_backend("chat", {
        "discord_id": discord_id,
        "username": username,
        "message": question,
    })

    if result.get("status") == "no_credits":
        await interaction.followup.send(
            embed=credits_embed(interaction.user, 0)
        )
        return

    if result.get("status") == "error":
        await interaction.followup.send(
            embed=error_embed(result.get("detail", "Something went wrong.")),
            ephemeral=True,
        )
        return

    reply       = result.get("reply", "")
    credits_left = result.get("credits_left", 0)
    total        = result.get("total_credits", 0)

    embed = discord.Embed(
        description=reply[:4000],
        color=discord.Color.blurple(),
    )
    embed.set_author(name=f"Asked by {interaction.user.display_name}")
    embed.set_footer(text=f"Credits: {credits_left}/{total} remaining")

    # Warn when low
    if 0 < credits_left <= 3:
        embed.add_field(
            name="⚠️ Running low",
            value=f"You have **{credits_left}** message(s) left. [Top up here]({WEBSITE_URL}/plans)",
            inline=False,
        )

    await interaction.followup.send(embed=embed)


@tree.command(name="credits", description="Check your remaining credits")
async def credits_cmd(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True, thinking=True)

    result = await call_backend("credits", {
        "discord_id": str(interaction.user.id),
        "username": str(interaction.user),
    })

    credits_left = result.get("credits_left", 0)
    total        = result.get("total_credits", FREE_MESSAGES)
    plan         = result.get("plan", "Free")

    embed = discord.Embed(title="Your credits", color=discord.Color.green())
    embed.add_field(name="Plan",           value=plan,          inline=True)
    embed.add_field(name="Credits left",   value=str(credits_left), inline=True)
    embed.add_field(name="Total",          value=str(total),    inline=True)
    embed.add_field(
        name="Top up",
        value=f"[Visit {WEBSITE_URL}/plans]({WEBSITE_URL}/plans)",
        inline=False,
    )
    await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="link", description="Link your Discord account to the website")
async def link(interaction: discord.Interaction):
    url = f"{WEBSITE_URL}/link-discord?discord_id={interaction.user.id}"
    embed = discord.Embed(
        title="Link your account",
        description=f"[Click here to link your Discord account]({url})\n\nThis lets you manage credits and billing on the website.",
        color=discord.Color.blurple(),
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


# ─── events ───────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    await tree.sync()
    print(f"Logged in as {bot.user} | Slash commands synced")


bot.run(DISCORD_TOKEN)
