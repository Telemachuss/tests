import os
import discord
from discord.ext import commands
from dotenv import load_dotenv
import asyncio
import signal
import sys
import logging

# Package imports - NEUE STRUKTUR
from ..database.swgoh_database import SWGOHDatabase
from ..utils.version import BotVersion, CURRENT_VERSION, CURRENT_CODENAME
from ..commands import Spielerabfrage, Account, Admin, Status, Factions, Start, Strikes, Urlaub, Mods
from ..commands.youtube import YouTubeNotifier

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

# Korrekte Intents ohne Privileged Intents
intents = discord.Intents.default()


class BatCommander(commands.Bot):
    """Main Bot Class - Community-Standard + Multi-Language Edition - Production Ready"""

    def __init__(self):
        super().__init__(command_prefix="!", intents=intents)

        # ZENTRALE Database-Instanz für alle Commands
        self.db = SWGOHDatabase()

        # Commands to load - NEUE HAUPTGRUPPEN STRUKTUR
        self.commands_to_load = [
            Admin,  # ZUERST - enthält Management Commands
            Start,  # Hauptmenü - alle Commands anzeigen
            Spielerabfrage,  # /spieler
            Account,  # /account
            Status,  # /status
            Factions,  # /faction
            Mods,  # /mods (Mod-Empfehlungssystem)
            Strikes,  # /strike-menu (Strike-System mit Auto-Officer-Erkennung)
            Urlaub,  # Urlaubsverwaltung (KEIN eigener Slash-Command - läuft über /gilden-menu)
            YouTubeNotifier,  # YouTube Benachrichtigungen (Owner-Only)
        ]

        # 🔥 FIX: Scheduler Management für Production
        self.scheduler_task = None
        self.is_shutting_down = False
        self.is_updating = False  # Bot-Blocking während Updates

    # 🔥 FIX: Wartungsmodus Hook + "Führe Befehl aus Sir!" Message
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Prüft vor JEDEM Command automatisch den Wartungsmodus + zeigt Bestätigung"""
        # Management Commands sind IMMER erlaubt (für Notfälle)
        management_commands = ['sync-commands', 'clear-commands', 'list-commands']

        if hasattr(interaction.command, 'name') and interaction.command.name in management_commands:
            return True

        # Prüfe Wartungsmodus ODER Update-Modus
        if self.db.is_maintenance_mode() or self.is_updating:
            # Wartungsnachricht senden
            title = "🛠️ Bot in Wartungspause" if self.db.is_maintenance_mode() else "🔧 Bot-Update läuft..."
            desc = "**Database Update läuft...**\n\nBitte warte kurz, der Bot ist gleich wieder verfügbar." if self.db.is_maintenance_mode() else "**Mod-Empfehlungen Update läuft...**\n\nBitte warte kurz, bin gleich wieder da!"

            embed = discord.Embed(
                title=title,
                description=desc,
                color=discord.Color.orange()
            )
            embed.add_field(
                name="⏱️ Status",
                value="🔄 Automatisches nächtliches Update",
                inline=False
            )
            embed.set_footer(text="Normalerweise um 03:00 Uhr • Dauert ca. 5-10 Minuten")

            try:
                await interaction.response.send_message(embed=embed, ephemeral=True)
            except:
                try:
                    await interaction.followup.send(embed=embed, ephemeral=True)
                except:
                    pass

            return False  # Command blockieren

        return True  # Command erlauben

    async def setup_hook(self):
        logging.info("🔧 setup_hook() started - loading commands...")
        print("Lade Commands...")
        for command_class in self.commands_to_load:
            try:
                await self.add_cog(command_class(self))
                logging.info(f"✅ Command loaded: {command_class.__name__}")
                print(f"OK Command geladen: {command_class.__name__}")
            except Exception as e:
                logging.error(f"❌ Failed to load {command_class.__name__}: {e}", exc_info=True)
                print(f"❌ Fehler beim Laden von {command_class.__name__}: {e}")

        # Commands werden in on_ready() gesynct (self.guilds ist hier noch leer!)
        logging.info("✅ All cogs loaded - commands will be synced in on_ready()")
        print("\n✅ Commands geladen - warte auf Discord-Verbindung...")

    async def _sync_management_commands(self):
        """🔥 AUTO-SYNC: Synct ALLE Commands automatisch beim Start"""
        print(f"\n🔧 Auto-Sync: Lade alle Commands zu allen Guilds...")
        logging.info(f"Starting auto command sync - {len(self.guilds)} guilds found")
        try:
            # Alle verfügbaren Commands sammeln
            all_commands = []
            for cog_name, cog in self.cogs.items():
                if hasattr(cog, '__cog_app_commands__'):
                    for cmd in cog.__cog_app_commands__:
                        all_commands.append(cmd)

            print(f"📋 Alle verfügbaren Commands: {[cmd.name for cmd in all_commands]}")

            if all_commands:
                # 🔥 SYNC ALLE COMMANDS zu ALLEN Guilds (Production-Ready)
                total_synced = 0
                for guild in self.guilds:
                    # Prüfe ob Commands bereits existieren
                    existing_commands = await self.tree.fetch_commands(guild=guild)
                    existing_names = {cmd.name for cmd in existing_commands}
                    new_names = {cmd.name for cmd in all_commands}

                    # Nur sync wenn Commands sich geändert haben
                    if existing_names != new_names:
                        print(f"🔄 Commands geändert - synce {guild.name}...")
                        self.tree.clear_commands(guild=guild)

                        for cmd in all_commands:
                            if not hasattr(cmd, 'guild') or cmd.guild is None:
                                cmd.guild = guild
                            self.tree.add_command(cmd, guild=guild)

                        synced = await self.tree.sync(guild=guild)
                        total_synced += len(synced)
                        print(f"✅ {len(synced)} Commands synced to {guild.name} ({guild.id})")
                    else:
                        # Commands bereits vorhanden - nur zum Tree hinzufügen
                        print(f"⏭️ {guild.name}: Commands bereits vorhanden - überspringe Sync")
                        for cmd in all_commands:
                            if not hasattr(cmd, 'guild') or cmd.guild is None:
                                cmd.guild = guild
                            self.tree.add_command(cmd, guild=guild)
                        total_synced += len(all_commands)

                print(f"🎯 Total: {total_synced} commands ready across {len(self.guilds)} guild(s)")
                print("✅ Commands persistent nach Restart!")
            else:
                print("⚠️ KEINE Commands gefunden!")

        except Exception as e:
            print(f"❌ Setup Fehler: {e}")
            # Notfall-Fallback - versuche für alle Guilds
            try:
                print("🚨 Notfall-Fallback...")
                for guild in self.guilds:
                    synced = await self.tree.sync(guild=guild)
                print(f"📄 Notfall: {len(synced)} Commands geladen")
            except Exception as fallback_error:
                print(f"❌ Kompletter Fail: {fallback_error}")

        # 🔥 FIX: Faction Counts Cache Preloading - verhindert UI-Blocking
        try:
            from ..commands.faction import preload_faction_counts
            await preload_faction_counts(self.db)
        except Exception as e:
            print(f"⚠️ Faction Cache Fehler: {e}")

        # 🔥 FIX: Proper Scheduler Management (kein Memory Leak)
        try:
            if not self.db.scheduler_running and not self.is_shutting_down:
                self.scheduler_task = asyncio.create_task(self.db.start_nightly_scheduler(self))
                print("✅ Database Scheduler gestartet (Production-Ready)")
        except Exception as e:
            print(f"⚠️ Scheduler Fehler: {e}")

        # 🔥 FIX: Signal Handlers für graceful shutdown
        self._setup_signal_handlers()

    def _setup_signal_handlers(self):
        """Setup signal handlers für graceful shutdown"""
        if sys.platform != 'win32':
            try:
                # Unix-style signals
                loop = asyncio.get_event_loop()
                for sig in [signal.SIGTERM, signal.SIGINT]:
                    loop.add_signal_handler(sig, lambda: asyncio.create_task(self.graceful_shutdown()))
            except Exception as e:
                print(f"⚠️ Signal handlers setup failed: {e}")

    async def graceful_shutdown(self):
        """🔥 FIX: Graceful shutdown - stoppt Scheduler und schließt Connections"""
        if self.is_shutting_down:
            return

        print("\n🛑 Bot shutdown initiated...")
        self.is_shutting_down = True

        try:
            # Stop scheduler
            if self.scheduler_task and not self.scheduler_task.done():
                print("⏹️ Stopping scheduler...")
                self.db.stop_scheduler()
                self.scheduler_task.cancel()
                try:
                    await self.scheduler_task
                except asyncio.CancelledError:
                    pass

            # Close HTTP Session (OPTIMIERUNG: Session Reuse Cleanup)
            print("🌐 Closing HTTP session...")
            if hasattr(self.db, 'close_http_session'):
                await self.db.close_http_session()

            # Close database connections
            print("🗄️ Closing database connections...")
            if hasattr(self.db, 'close_connections'):
                await self.db.close_connections()

            print("✅ Graceful shutdown completed")

        except Exception as e:
            print(f"⚠️ Error during shutdown: {e}")

    async def close(self):
        """Override close to ensure cleanup"""
        await self.graceful_shutdown()
        await super().close()

    async def on_ready(self):
        # 🔥 SYNC MANAGEMENT COMMANDS (erst hier sind Guilds verfügbar!)
        if not hasattr(self, '_commands_synced'):
            await self._sync_management_commands()
            self._commands_synced = True

            # 🔥 Bot Online Notification in System-Channel jeder Guild
            for guild in self.guilds:
                # Suche System-Channel (Standard für Bot-Messages)
                channel = guild.system_channel
                if channel and channel.permissions_for(guild.me).send_messages:
                    try:
                        embed = discord.Embed(
                            title="🚀 Bat Commander Online",
                            description=f"**{CURRENT_CODENAME}** ist bereit!",
                            color=discord.Color.green()
                        )
                        embed.add_field(
                            name="📦 Version",
                            value=f"`{CURRENT_VERSION}`",
                            inline=True
                        )
                        embed.add_field(
                            name="⚙️ Commands",
                            value="Nutze `/start` für alle Commands",
                            inline=True
                        )
                        embed.set_footer(text=f"Build: {BotVersion.get_build_date()}")
                        await channel.send(embed=embed)
                    except:
                        pass  # Kein Fehler wenn Send fehlschlägt

        # Schöne optische Anzeige beim Start mit Version-System
        print("\n" + "=" * 60)
        print("🚀 Bat Commander Online - PRODUCTION READY")
        print(f"{CURRENT_CODENAME}")
        print(f"Version: {CURRENT_VERSION} • Build: {BotVersion.get_build_date()}")
        print("=" * 60)

        print("\n📋 ALLE Commands automatisch verfügbar:")
        print("• `/start` - Hauptmenü mit allen Commands")
        print("• `/spieler` - Spieler-Profile, Fraktionen, Debug")
        print("• `/account` - Account verknüpfen/lösen")
        print("• `/faction` - 45 Fraktionen durchsuchen")
        print("• `/mods` - Mod-Empfehlungen (Top-Spieler Analyse)")
        print("• `/strike-menu` - Strike-System (Auto-Officer-Erkennung)")
        print("• `/gilden-menu` - Gilden Verwaltung")
        print("• `/admin` - Database Update (Owner)")
        print("• `/status` - Bot-Status und Ping")

        print("\n🔧 Management Commands (Owner)")
        print("• `/sync-commands` - Manueller Re-Sync falls nötig")
        print("• `/clear-commands` - Commands löschen")
        print("• `/list-commands` - Commands auflisten")

        print("\n🎯 Auto-Sync Feature")
        print("• Alle Commands sofort verfügbar nach Bot-Start")
        print("• Kein manuelles /sync-commands mehr nötig")
        print("• Production-Ready für Multi-Guild Betrieb")

        print(f"\n🗄️ PostgreSQL • {BotVersion.get_short_version()}")

        # 🔥 Production Features
        print("\n⚡ PRODUCTION FEATURES:")
        print("• Connection Pool (100+ concurrent users)")
        print("• Rate Limiting (spam protection)")
        print("• Graceful shutdown (no memory leaks)")
        print("• Scheduler management (proper cleanup)")
        print("• Hauptgruppen-Commands mit Dropdown-UI")
        print("• Wartungsmodus (nächtliche Updates)")

        # Development-Info falls Alpha/Beta
        if BotVersion.is_development():
            print(f"\n⚠️ DEVELOPMENT VERSION - {BotVersion.STAGE.upper()}")

        print("=" * 60) 