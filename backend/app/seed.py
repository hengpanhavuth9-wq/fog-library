"""Idempotent seed corpus and shared chapter indexing helpers for The Fog Library."""

from __future__ import annotations

import json
import sqlite3
import uuid

from .auth import utc_now_iso
from .config import settings
from .rag.chunker import chunk_chapter
from .rag.embeddings import embedding_engine
from .seed_books_extra import EXTRA_SEED_BOOKS


def index_chapter_chunks(
    conn: sqlite3.Connection,
    book_id: str,
    chapter_id: str,
    chapter_number: int,
    chapter_title: str,
    content: str,
    embed_now: bool = True,
) -> int:
    """Chunk a chapter, update chunks + chunks_fts, and optionally compute embeddings."""
    conn.execute("DELETE FROM chunks WHERE chapter_id = ?", (chapter_id,))
    conn.execute("DELETE FROM chunks_fts WHERE chapter_id = ?", (chapter_id,))

    pieces = chunk_chapter(
        content,
        target_words=settings.chunk_target_words,
        overlap_words=settings.chunk_overlap_words,
    )
    if not pieces:
        embedding_engine.invalidate_cache()
        return 0

    vectors = embedding_engine.embed_texts([p.content for p in pieces]) if embed_now else None

    chunk_rows = []
    fts_rows = []
    for idx, piece in enumerate(pieces):
        cid = f"chk_{uuid.uuid4().hex[:12]}"
        blob = vectors[idx].tobytes() if vectors is not None else None
        chunk_rows.append(
            (
                cid,
                book_id,
                chapter_id,
                chapter_number,
                piece.chunk_index,
                piece.content,
                piece.char_start,
                piece.char_end,
                piece.token_count,
                blob,
            )
        )
        fts_rows.append((cid, book_id, chapter_id, chapter_number, chapter_title, piece.content))

    conn.executemany(
        """
        INSERT INTO chunks (
            id, book_id, chapter_id, chapter_number, chunk_index,
            content, char_start, char_end, token_count, embedding
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        chunk_rows,
    )
    conn.executemany(
        """
        INSERT INTO chunks_fts (chunk_id, book_id, chapter_id, chapter_number, title, content)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        fts_rows,
    )
    embedding_engine.invalidate_cache()
    return len(pieces)


SEED_BOOKS = [
    {
        "id": "book_lotm_v1",
        "slug": "lord-of-the-mysteries-vol-1",
        "title": 'Lord of the Mysteries, Vol. 1: "Clown"',
        "author": "Cuttlefish That Loves Diving",
        "subtitle": "Companion Study Edition · Original Chapter Notes",
        "genre": "Dark Fantasy Mystery",
        "cover_accent": "#8c1f33",
        "description": (
            "Zhou Mingrui wakes in the Victorian steam-and-gaslight city of Tingen inside the body of "
            "Klein Moretti. Set your reading bookmark to prevent spoilers across all seven story stages."
        ),
        "default_bookmark": 2,
        "has_pathway": True,
        "pathway": [
            {"rank": "Sequence 9", "name": "Seer", "unlock_chapter": 4, "note": "Divination, spirit vision, danger intuition."},
            {"rank": "Sequence 8", "name": "Clown", "unlock_chapter": 6, "note": "Agility, balance, combat intuition, emotional control."},
            {"rank": "Sequence 7", "name": "Not revealed in Vol. 1", "unlock_chapter": 99, "note": "Future sequence beyond Volume 1."},
        ],
        "suggested_questions": [
            "Who is The Fool?",
            "What is a Beyonder?",
            "Who has the notebook?",
            "What happens to Dunn?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "A Stranger's Body",
                "summary": "Zhou Mingrui wakes up as Klein Moretti in Tingen with a head wound and must pass as himself in front of Benson and Melissa.",
                "content": (
                    "A man from modern Earth named Zhou Mingrui awakens in an unfamiliar Victorian bedroom with a throbbing "
                    "headache and dried blood near his temple. Fragmented memories reveal that he now inhabits the body of "
                    "Klein Moretti, a recent history graduate of Khoy University living in the northern industrial city of Tingen. "
                    "On the desk lies an open notebook bearing a chilling handwritten entry: everyone will die, including me.\n\n"
                    "Before Zhou Mingrui can make sense of his transmigration, he must survive ordinary daily life without exposing "
                    "his secret. Klein lives in a modest rented apartment with his practical older brother Benson and his clever younger "
                    "sister Melissa, who repairs clockwork mechanisms and frets over household bread and coal. Their warmth and shared "
                    "struggles give Zhou Mingrui an immediate emotional anchor in this gaslight world of steam carriages and crimson moonlight.\n\n"
                    "Inspecting the room and Klein's revolver reveals signs of a violent incident involving two fellow history graduates, "
                    "Welch and Naya, who had been studying an ancient notebook from the Fourth Epoch. Determined to understand what killed "
                    "the original Klein and whether he can return to Earth, Zhou Mingrui decides to replicate the luck enhancement ritual "
                    "he had performed just before blacking out in his previous life."
                ),
            },
            {
                "number": 2,
                "title": "Above the Gray Fog",
                "summary": "Klein's luck ritual pulls him into an endless realm above a gray fog, where he adopts the persona of The Fool and convenes the Tarot gathering.",
                "content": (
                    "Seeking a way back to Earth, Klein Moretti takes four steps counterclockwise while chanting a cryptic incantation "
                    "during the quiet hours of the night. Instead of returning home, his spirit body is torn upward into a silent, boundless "
                    "expanse suspended above a sea of swirling gray fog. Towering stone pillars support an ancient palace dome, and a long "
                    "mottled bronze table stretches down the center of the hall.\n\n"
                    "When Klein touches two shimmering crimson stars hovering near the table, he accidentally pulls the astral projections "
                    "of two distant strangers into the misty palace. Audrey Hall, an observant young noblewoman from Backlund, and Alger Wilson, "
                    "a cautious veteran sailor of the Church of the Lord of Storms, stare in awe at the towering hall and the shrouded figure "
                    "seated at the head of the table.\n\n"
                    "Realizing they assume he is a slumbering ancient deity, Klein improvises calmly and adopts the title of The Fool. "
                    "Audrey takes the codename Justice and Alger chooses The Hanged Man, inaugurating regular Monday meetings known as the "
                    "Tarot gathering. Above the gray fog, they agree to trade hidden lore, Beyonder formulas, and Roselle diary pages under "
                    "The Fool's silent supervision."
                ),
            },
            {
                "number": 3,
                "title": "Joining the Nighthawks",
                "summary": "Captain Dunn Smith questions Klein about the deaths of Welch and Naya, introducing him to the Nighthawks and the Beyonder world.",
                "content": (
                    "Because Welch and Naya died under bizarre circumstances linked to the Fourth Epoch, the local police hand the case to "
                    "specialists. Captain Dunn Smith, a calm, forgetful man with deep gray eyes, visits Klein alongside his perceptive subordinate "
                    "Leonard Mitchell. Dunn uses subtle dream-walking techniques to inspect Klein's memories, though the gray fog shields Zhou "
                    "Mingrui's deepest secrets.\n\n"
                    "Rather than treating Klein as a suspect, Dunn explains that supernatural powers are real and tightly guarded by the orthodox "
                    "churches. Those who harness occult power are called Beyonders: ordinary people who drink meticulously prepared potions ranked "
                    "into nine Sequences, where a lower number signifies greater strength. Yet power carries an ever-present danger—without "
                    "mental discipline, a Beyonder risks losing control and mutating into a monster.\n\n"
                    "Dunn leads Klein into the Blackthorn Security Company, the public front for the Tingen division of the Nighthawks under the "
                    "Church of the Evernight Goddess. Offered a steady salary as civilian staff to help analyze historical documents and keep watch "
                    "over dangerous artifacts, Klein accepts—gaining legal protection, a modest income for Benson and Melissa, and access to "
                    "classified mystical archives."
                ),
            },
            {
                "number": 4,
                "title": "Becoming a Seer",
                "summary": "Klein chooses and drinks the Sequence 9 Seer potion, unlocking Spirit Vision and divination as the Antigonus notebook hunt intensifies.",
                "content": (
                    "After studying the available pathways inside the Nighthawks' underground armory and recalling Roselle Gustav's hidden diary "
                    "notes from the Tarot gathering, Klein asks Captain Dunn Smith for permission to become a full Beyonder. Rather than the "
                    "combat-focused Sleepless or Corpse Collector paths, Klein requests the Sequence 9 Seer potion, which aligns with his mystical "
                    "intuition and investigative work.\n\n"
                    "Once the potion is brewed from star crystals, Lavos squid blood, and night-vanilla extracts, Klein drinks the shimmering "
                    "violet liquid in the presence of Dunn. Intense illusions surge through his mind before settling into clarity. He gains "
                    "Spirit Vision—allowing him to read the emotional colors and health auras of living beings—alongside spiritual intuition and "
                    "a natural mastery of pendulum, dream, and tarot divination.\n\n"
                    "Soon after his advancement, the Nighthawks uncover the origin of the dangerous relic tied to the original Klein's death: "
                    "the Antigonus family notebook. Sealed beneath layers of ancient curses and madness, the notebook threatens to unleash "
                    "catastrophe across Tingen if it falls into the wrong hands, forcing Klein to put his new Seer abilities to immediate use."
                ),
            },
            {
                "number": 5,
                "title": "The Notebook Hunt",
                "summary": "Divination leads the Nighthawks to Ray Bieber and the Secret Order, ending in a fierce clash that yields the Clown potion formula.",
                "content": (
                    "Using spirit pendulum divination amplified above the gray fog, Klein narrows down the whereabouts of the missing Antigonus "
                    "family notebook within Tingen's dock and harbor districts. Investigators trace its trail to Ray Bieber, a desperate descendant "
                    "who pawned his family heirlooms and fled with the cursed tome, drawn slowly toward madness by its lingering whisper.\n\n"
                    "The hunt turns lethal when a hidden organization called the Secret Order enters Tingen to seize the notebook for themselves. "
                    "Their operatives ambush Klein and shadow the harbor warehouse, forcing the Nighthawks into a coordinated nocturnal raid. "
                    "During the battle, Ray Bieber is driven into grotesque mutation by the notebook's power before Dunn Smith and the Nighthawk "
                    "squad subdue and eliminate him.\n\n"
                    "In the aftermath, the Antigonus family notebook is finally secured behind Chanis Gate. Examining the fallen Secret Order "
                    "member's possessions and divining the clues safely above the gray fog, Klein obtains the authentic formula for Sequence 8 "
                    "of his pathway: Clown. Along the way, he also discovers the crucial 'acting method'—digestion of a potion accelerates "
                    "when a Beyonder genuinely embodies its symbolic name."
                ),
            },
            {
                "number": 6,
                "title": "Becoming a Clown",
                "summary": "Klein digests the Seer potion via the acting method and advances to Sequence 8 Clown as sinister cases escalate across Tingen.",
                "content": (
                    "Applying the acting method rigorously—offering readings at a divination club and reminding himself that a Seer must respect "
                    "fate rather than force it—Klein fully digests the Sequence 9 potion in record time. With the ingredients assembled through "
                    "the Tarot gathering and Nighthawk channels, he brews and consumes the Sequence 8 Clown potion.\n\n"
                    "The Clown advancement grants Klein extraordinary agility, pinpoint balance, acrobatic precision, paper-weapon dexterity, "
                    "and sharp combat intuition capable of sensing danger seconds before an attack lands. Just as importantly, it deepens his "
                    "control over facial expressions and emotions, enabling him to wear a calm smile even while confronting unspeakable horror.\n\n"
                    "Yet peace in Tingen rapidly fractures. A string of seemingly unrelated coincidences—crimson chimneys, vanished researchers, "
                    "and ominous prophecies—begins converging around the Moretti household and Blackthorn Security Company. While Klein trains "
                    "his new Clown abilities and supports Audrey and Alger's growth in the Tarot Club, an unseen orchestrator quietly moves "
                    "pieces toward a catastrophic climax."
                ),
            },
            {
                "number": 7,
                "title": "The Finale in Tingen",
                "summary": "Megose's unnatural pregnancy threatens Tingen; Dunn Smith dies stopping it, Ince Zangwill kills Klein, and Klein revives before departing for Backlund.",
                "content": (
                    "The string of bizarre coincidences culminates at Blackthorn Security Company when Megose arrives carrying the True Creator's "
                    "unnatural spawn in her womb. Her belly swells with horrifying aura that threatens to rupture all of Tingen into ruin. "
                    "With no time for reinforcements from the cathedral, Captain Dunn Smith swallows the saint-level remains of former Nighthawks, "
                    "pushes his Beyonder powers beyond the brink of control, and sacrifices his own life to destroy the descending corruption.\n\n"
                    "Amid the wreckage, the true mastermind steps out of the shadows: Ince Zangwill, a rogue former archbishop wielding the "
                    "Sealed Artifact 0-08, a quill whose written sentences warp fate into reality. Having manipulated every coincidence from afar, "
                    "Ince Zangwill pierces Klein's heart and leaves him dead on the floor of the Nighthawk headquarters.\n\n"
                    "Days later, inside Klein's coffin at the cemetery, the mysterious power of the gray fog repairs his fatally wounded body "
                    "and brings him back to life. Heartbroken to leave Benson and Melissa believing he died a hero so they remain safe from "
                    "retaliation, Klein boards a steam train alone for the metropolis of Backlund—carrying Dunn's memory and vowing to hunt down "
                    "Ince Zangwill."
                ),
            },
        ],
        "catalog": [
            ("R01", 1, "Person", "Klein Moretti", "A recent history graduate in Tingen whose body Zhou Mingrui now lives in.", "klein hero protagonist main character who"),
            ("R02", 1, "Person", "Zhou Mingrui", "A man from modern Earth who wakes up as Klein and wants to get home.", "zhou transmigrate earth isekai home goal want"),
            ("R03", 1, "People", "Benson and Melissa", "Klein's older brother and younger sister. Home with them is his anchor.", "family brother sister benson melissa siblings"),
            ("R04", 1, "Place", "Tingen", "The Victorian-style city of steam and gaslight where Klein lives.", "tingen city setting where world"),
            ("R05", 2, "Place", "Above the gray fog", "A hidden space Klein can enter by ritual and bring others into.", "gray grey fog space castle ritual luck"),
            ("R06", 2, "Group", "The Tarot gathering", "Secret meetings above the fog where members take tarot names and trade information.", "tarot club gathering meeting members"),
            ("R07", 2, "Person", "The Fool", "The identity Klein adopts at the gathering, posing as a powerful, ancient being.", "fool who klein bluff title"),
            ("R08", 2, "Person", "Audrey Hall", "A young noblewoman who joins the gathering as Justice.", "audrey justice noble"),
            ("R09", 2, "Person", "Alger Wilson", "A man of the sea who joins the gathering as The Hanged Man.", "alger hanged man sailor"),
            ("R10", 3, "Person", "Dunn Smith", "Captain of the Tingen Nighthawks, who recruits Klein.", "dunn captain leader recruit"),
            ("R11", 3, "Group", "The Nighthawks", "A unit of the Church of the Evernight Goddess that handles supernatural cases.", "nighthawks church evernight goddess job police"),
            ("R12", 3, "Term", "Beyonder", "A person who gains supernatural abilities by drinking a potion. Losing control is a constant risk.", "beyonder potion power magic risk sequence system"),
            ("R13", 3, "Person", "Leonard Mitchell", "A Nighthawk and Klein's colleague.", "leonard colleague poet"),
            ("R14", 4, "Term", "Seer (Sequence 9)", "Klein's first potion. It brings divination and spirit vision.", "seer sequence 9 divination spirit vision ability first potion"),
            ("R15", 4, "Object", "Antigonus family notebook", "A dangerous notebook tied to the original Klein's death, which the Nighthawks need to recover.", "antigonus notebook book death mystery"),
            ("R16", 5, "Person", "Ray Bieber", "The holder of the Antigonus notebook, killed by the Nighthawks.", "ray bieber holder who has notebook"),
            ("R17", 5, "Group", "The Secret Order", "A hidden organisation whose members cross paths violently with Klein.", "secret order enemy cult clown formula"),
            ("R18", 6, "Term", "Clown (Sequence 8)", "Klein's second step on the pathway, which sharpens agility and combat intuition.", "clown sequence 8 advance ability second potion volume title"),
            ("R19", 7, "Person", "Megose", "A woman whose unnatural pregnancy becomes a threat to all of Tingen.", "megose baby pregnancy finale"),
            ("R20", 7, "Person", "Ince Zangwill", "The enemy who strikes down Klein at the end of the volume.", "ince zangwill villain enemy kill ending 0-08"),
            ("R21", 7, "Event", "Dunn's sacrifice", "Captain Dunn Smith dies stopping Megose.", "dunn die dies death sacrifice captain ending happens"),
        ],
    },
    {
        "id": "book_frankenstein",
        "slug": "frankenstein-modern-prometheus",
        "title": "Frankenstein; or, The Modern Prometheus",
        "author": "Mary Shelley",
        "subtitle": "Annotated Study Edition · Public Domain Classic",
        "genre": "Gothic Science Fiction",
        "cover_accent": "#2d5a4c",
        "description": (
            "Victor Frankenstein's ambition to conquer death leads to the creation of an intelligent, "
            "abandoned Creature—sparking a tragic pursuit from Geneva to the Arctic ice."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Letters", "name": "Arctic Frame Narrative", "unlock_chapter": 1, "note": "Captain Walton rescues Victor on the northern ice."},
            {"rank": "Ingolstadt", "name": "Creation & Flight", "unlock_chapter": 3, "note": "Victor animates the Creature and flees his laboratory."},
            {"rank": "De Lacey", "name": "The Creature's Voice", "unlock_chapter": 4, "note": "Language, literature, and rejection teach the Creature grief."},
            {"rank": "Arctic Ice", "name": "Final Pursuit", "unlock_chapter": 6, "note": "Creator and Creature meet their end near the North Pole."},
        ],
        "suggested_questions": [
            "Why did Victor Frankenstein abandon his creation?",
            "How did the Creature learn to speak and read?",
            "Who is Robert Walton?",
            "What does the Creature demand in Chapter 5?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Walton's Arctic Letters",
                "summary": "Explorer Robert Walton writes to his sister Margaret while his ship becomes trapped in Arctic pack ice and rescues a frostbitten Victor Frankenstein.",
                "content": (
                    "Aboard a vessel bound for the uncharted North Pole, Captain Robert Walton writes letters home to his sister Margaret "
                    "Saville in England. Driven by an insatiable thirst for discovery and glory, Walton hopes to chart a northern passage "
                    "and unlock the secret of the magnetic pole. Yet he confides a deep loneliness: he longs for a true friend of equal "
                    "mind and noble spirit.\n\n"
                    "When shifting sea ice traps the ship miles from shore, the crew witnesses an astonishing sight across the frozen plain—"
                    "a giant figure driving a dog-drawn sledge north at impossible speed. The next morning, stranded on a drifting floe, "
                    "they rescue a second traveler near death from exhaustion and frostbite: Victor Frankenstein.\n\n"
                    "Once restored by warm broth and firelight, Victor recognizes Walton's dangerous obsession with glory. Wishing to spare "
                    "the captain his own ruin, Victor begins recounting the tragic history of his family in Geneva, his scientific hubris, "
                    "and the living being he brought into the world."
                ),
            },
            {
                "number": 2,
                "title": "Victor's Obsession in Ingolstadt",
                "summary": "Following his mother's death from scarlet fever, Victor leaves Geneva for the University of Ingolstadt and grows obsessed with conquering mortality.",
                "content": (
                    "Growing up in Geneva surrounded by his devoted parents, his gentle cousin Elizabeth Lavenza, and his loyal friend Henry "
                    "Clerval, Victor Frankenstein first immerses himself in forgotten alchemists such as Cornelius Agrippa and Paracelsus. "
                    "When lightning splits an ancient oak tree outside the family estate, electricity and natural philosophy replace his "
                    "boyhood fantasies.\n\n"
                    "Tragedy strikes just before Victor departs for the University of Ingolstadt: Elizabeth contracts scarlet fever, and "
                    "Victor's mother Caroline dies after nursing her back to health. Shattered by grief, Victor channels his sorrow into an "
                    "all-consuming scientific ambition—not merely to study life, but to banish death itself.\n\n"
                    "At Ingolstadt, Professor Waldman encourages Victor to unite modern chemistry and anatomy. Locking himself in a solitary "
                    "upper-floor workshop for nearly two years, Victor neglects letters from Geneva and his own failing health as he gathers "
                    "bones from charnel houses and prepares to infuse spark into lifeless matter."
                ),
            },
            {
                "number": 3,
                "title": "The Creation and Flight",
                "summary": "On a dreary November night, Victor animates the eight-foot Creature, recoils in horror at its yellow eyes, and abandons it.",
                "content": (
                    "On a dreary night of November, rain pattering against the windowpane, Victor Frankenstein completes his instruments and "
                    "infuses a spark of life into the assembled limbs stretched across his workbench. At once, the Creature's dull yellow eye "
                    "opens, its chest heaves with a convulsive breath, and its limbs stir with terrifying vitality.\n\n"
                    "Two years of breathless obsession collapse instantly into revulsion. Designed at towering eight-foot proportions for "
                    "technical ease, the Creature's watery eyes, translucent yellow skin, and blackened lips fill Victor with unbearable horror. "
                    "Unable to face what he has made, Victor rushes from the laboratory and collapses onto his bed, haunted by nightmares of "
                    "Elizabeth turning into his dead mother's corpse.\n\n"
                    "When Victor wakes to find the Creature standing beside his curtains reaching toward him with an ambiguous expression, "
                    "he flees into the courtyard until morning. Henry Clerval arrives unexpectedly in Ingolstadt and nurses Victor through "
                    "months of nervous fever, while the abandoned Creature vanishes alone into the German forests."
                ),
            },
            {
                "number": 4,
                "title": "The Creature at De Lacey Cottage",
                "summary": "Hiding beside a modest cottage, the Creature secretly learns language, empathy, and literacy by observing the exiled De Lacey family.",
                "content": (
                    "Months later, after tragedy strikes Geneva with the murder of Victor's young brother William and the unjust execution "
                    "of Justine Moritz, Victor confronts the Creature high upon the glaciers of Mont Blanc. Rather than attacking blindly, "
                    "the Creature speaks with piercing eloquence and demands that his creator listen to his story.\n\n"
                    "He describes waking in confusion to cold, hunger, and blinding sunlight, terrified by villagers who threw stones at his "
                    "deformed appearance. Taking shelter in a hovel attached to a cottage, the Creature secretly observed an impoverished, "
                    "loving family—blind old De Lacey, Felix, Agatha, and Safie—for an entire year. By listening through a crack in the "
                    "wood and watching Safie's lessons, he mastered spoken language and learned to read.\n\n"
                    "Three classic books found in a discarded portmanteau—Paradise Lost, Plutarch's Lives, and The Sorrows of Young Werther—"
                    "awakened his longing for love and justice. Yet when he finally dared reveal himself to blind De Lacey, Felix returned "
                    "and drove him out with blows, turning the Creature's yearning for companionship into bitter despair."
                ),
            },
            {
                "number": 5,
                "title": "The Demand for a Companion",
                "summary": "The Creature demands that Victor build him a female companion; Victor agrees, travels to Scotland, then destroys the second body in terror.",
                "content": (
                    "Concluding his narrative on the icy mountain slopes, the Creature makes a single stark proposal: Victor must construct "
                    "a female companion as solitary and monstrous as himself. Together, the Creature promises, they will vanish forever into "
                    "the uninhabited wilds of South America and harm no human being again. If Victor refuses, the Creature vows to annihilate "
                    "everything Victor loves.\n\n"
                    "Reluctantly swayed by guilt and fear for his family, Victor agrees and travels to Great Britain with Henry Clerval "
                    "to complete the work in isolation on a remote island of the Orkneys in Scotland. Yet half-finished before his workbench, "
                    "Victor imagines a race of monsters propagating across the earth and turning against humankind.\n\n"
                    "Seeing the Creature smiling grimly through the moonlight at the window, Victor tears the half-formed female body to "
                    "pieces and dumps the remains into the sea. Enraged beyond mercy, the Creature utters a chilling oath: 'I shall be with "
                    "you on your wedding-night'—soon claiming both Henry Clerval and Elizabeth Lavenza."
                ),
            },
            {
                "number": 6,
                "title": "The Arctic Pursuit",
                "summary": "Having lost everyone he loved, Victor chases the Creature across Europe to the Arctic ice, dying aboard Walton's ship as the Creature grieves.",
                "content": (
                    "After Elizabeth's murder on their wedding night and his father's death from grief, Victor Frankenstein dedicates the "
                    "remnant of his life to vengeance. Leaving Geneva behind, he pursues the Creature across the Mediterranean, the Russian "
                    "steppes, and the frozen wastes of Siberia, guided at times by mocking provisions and carved messages left by his quarry "
                    "so the chase will not end prematurely.\n\n"
                    "On Walton's icebound ship, Victor finishes his tale and dies of exhaustion, urging the captain to renounce reckless "
                    "ambition. Walton turns the ship southward when his crew threatens mutiny rather than perish in the polar pack ice.\n\n"
                    "That night, Walton discovers the towering Creature weeping beside Victor's coffin. Filled with remorse and self-loathing "
                    "rather than triumph, the Creature confesses that destroying his maker brought him no peace, and leaps onto an ice raft "
                    "to drift into the northern darkness and end his own existence."
                ),
            },
        ],
        "catalog": [
            ("F01", 1, "Person", "Robert Walton", "An ambitious Arctic explorer whose letters frame Victor Frankenstein's confession.", "walton captain explorer letters arctic ship"),
            ("F02", 2, "Person", "Victor Frankenstein", "A Genevan scientist whose grief and ambition drive him to create artificial life.", "victor frankenstein scientist geneva ingolstadt"),
            ("F03", 2, "Person", "Elizabeth Lavenza", "Victor's adopted cousin and fiancée, a symbol of warmth and domestic peace.", "elizabeth lavenza cousin bride geneva"),
            ("F04", 3, "Person", "The Creature", "An eight-foot sentient being abandoned at birth by Victor, shaped by rejection.", "creature monster creation eight foot yellow eyes"),
            ("F05", 3, "Person", "Henry Clerval", "Victor's loyal childhood friend who studies humanities and cares for Victor in illness.", "henry clerval friend loyal ingolstadt scotland"),
            ("F06", 4, "People", "De Lacey Family", "An exiled blind father and his children from whom the Creature secretly learns language.", "de lacey cottage blind safie felix agatha language"),
            ("F07", 4, "Place", "Mont Blanc", "The Alpine glacier where Victor and the Creature confront one another.", "mont blanc glacier alps confrontation"),
            ("F08", 5, "Place", "Orkney Islands", "Remote Scottish islands where Victor builds and then destroys a second companion.", "orkney scotland second companion female"),
        ],
    },
    {
        "id": "book_art_of_war",
        "slug": "the-art-of-war-sun-tzu",
        "title": "The Art of War",
        "author": "Sun Tzu",
        "subtitle": "Annotated Study Edition · Classical Strategy",
        "genre": "Classical Strategy",
        "cover_accent": "#76591b",
        "description": (
            "Sun Tzu's foundational treatise on strategy, deception, logistics, and winning conflicts "
            "through superior preparation and positioning rather than brute attrition."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Ch. 1–2", "name": "Calculations & Logistics", "unlock_chapter": 2, "note": "Five constant factors and the cost of prolonged war."},
            {"rank": "Ch. 3–4", "name": "Stratagem & Positioning", "unlock_chapter": 4, "note": "Subduing without battle and becoming invincible first."},
            {"rank": "Ch. 5–6", "name": "Momentum & Formlessness", "unlock_chapter": 6, "note": "Direct/indirect force (Zheng/Qi) and flowing like water."},
        ],
        "suggested_questions": [
            "What are the five constant factors in Chapter 1?",
            "Why does Sun Tzu warn against prolonged warfare?",
            "What does winning without fighting mean?",
            "How does Sun Tzu compare an army to water?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Laying Plans (Initial Estimates)",
                "summary": "War is governed by five constant factors and rests upon deception, calculation, and moral alignment before a single march begins.",
                "content": (
                    "Sun Tzu declares that the art of war is of vital importance to the state—a matter of life and death, the road either "
                    "to safety or to ruin. Consequently, strategy must be appraised through five constant factors before committing troops: "
                    "Moral Law (which aligns people with their ruler), Heaven (seasons, weather, night and day), Earth (distances, terrain, "
                    "danger and security), the Commander (wisdom, sincerity, benevolence, courage, and strictness), and Method and Discipline.\n\n"
                    "The general who thoroughly compares both sides across these five dimensions in the temple council predicts victory accurately; "
                    "the general who neglects calculation is already defeated before marching. Preparation is never guesswork—it is disciplined "
                    "comparative assessment.\n\n"
                    "Above all, Sun Tzu emphasizes that all warfare is based on deception. When able to attack, appear unable; when using forces, "
                    "appear inactive; when near, make the enemy believe you are far away; when far away, appear close. Strike where the enemy "
                    "is unprepared and appear where you are not expected."
                ),
            },
            {
                "number": 2,
                "title": "Waging War (Economic Discipline)",
                "summary": "Prolonged campaigns exhaust treasuries and morale; wise commanders prize swift, decisive action and living off captured provisions.",
                "content": (
                    "Mobilizing a hundred thousand troops with chariots, armor, and supply wagons costs enormous sums every single day. "
                    "Therefore, Sun Tzu insists that the supreme aim in waging war is swift victory rather than protracted sieges. There is "
                    "no instance of a nation benefiting from prolonged warfare, because extended campaigns dull weapons, dampen morale, empty "
                    "the treasury, and invite opportunistic neighbors to strike.\n\n"
                    "A wise general avoids repeated levies of men and grain from home. Instead, the army carries minimal equipment from its "
                    "own state and provisions itself efficiently on the campaign, turning captured enemy supplies to multiply the force's strength. "
                    "One cartload of the enemy's provisions equals twenty of one's own brought over long supply lines.\n\n"
                    "To sustain fighting spirit, commanders must reward soldiers generously when capturing spoils and treat prisoners well, "
                    "using captured strength to augment their own rather than needlessly destroying resources."
                ),
            },
            {
                "number": 3,
                "title": "Attack by Stratagem",
                "summary": "Supreme excellence is breaking the enemy's resistance without fighting; know the enemy and know yourself to face a hundred battles safely.",
                "content": (
                    "In the practical art of war, taking an enemy state intact is superior to shattering it; capturing an entire army is far "
                    "better than annihilating it in blood. Fighting and conquering in every battle is not supreme excellence—supreme excellence "
                    "consists in breaking the enemy's resistance without fighting.\n\n"
                    "Thus, the highest form of generalship is to balk the enemy's plans; the next best is to disrupt their alliances; the next "
                    "is to attack their army in the field; and the worst policy of all is to besiege walled cities, which consumes months and "
                    "slaughters soldiers against stone fortifications.\n\n"
                    "Sun Tzu closes with his enduring maxim on self-awareness and intelligence: if you know the enemy and know yourself, you "
                    "need not fear the result of a hundred battles. If you know yourself but not the enemy, for every victory you will also "
                    "suffer a defeat. If you know neither, you will succumb in every battle."
                ),
            },
            {
                "number": 4,
                "title": "Tactical Dispositions",
                "summary": "First make yourself invincible through defense, then wait for an opening in the enemy's posture; victorious warriors win first and then go to war.",
                "content": (
                    "Ancient masters of war first put themselves beyond the possibility of defeat, and then waited for an opportunity to defeat "
                    "the enemy. Security against defeat lies in our own hands, but the opportunity to defeat the enemy is provided by the enemy's "
                    "own mistakes.\n\n"
                    "Hence, defense belongs to insufficiency while attack belongs to superabundance. Skilled commanders hide beneath the deepest "
                    "earth when defending and strike from the highest heavens when attacking—preserving themselves while achieving complete victory. "
                    "True mastery looks effortless and attracts neither flashy praise for cleverness nor acclaim for courage, because its victories "
                    "contain no risky drama.\n\n"
                    "Victorious warriors win first and then go to war, while defeated warriors go to war first and then seek to win. Sound "
                    "measurement of terrain leads to estimation of quantities, calculation, comparison of forces, and finally decisive superiority."
                ),
            },
            {
                "number": 5,
                "title": "Energy and Strategic Momentum (Shi)",
                "summary": "Managing large armies mirrors small ones through organization; combining direct (Zheng) and extraordinary (Qi) moves unleashes irresistible momentum.",
                "content": (
                    "Commanding a vast army is fundamentally the same as commanding a few soldiers: it is a matter of clear division, signaling "
                    "flags, and drum-and-gong coordination. In battle, forces engage through two complementary modes: direct (Zheng) maneuvers "
                    "that fix the opponent, and indirect or extraordinary (Qi) maneuvers that decide victory.\n\n"
                    "Combined creatively, direct and indirect tactics form an inexhaustible cycle like heaven and earth, or the five musical "
                    "notes that generate endless melodies. Strategic momentum—Shi—is like rushing water tossing boulders aside, or the swift "
                    "strike of a falcon whose timing snaps its prey in an instant.\n\n"
                    "A clever general seeks victory from the overall situation and momentum rather than demanding perfection from individual "
                    "subordinates. He selects the right people and lets rolling momentum, like logs plunging down a steep mountain, do the work."
                ),
            },
            {
                "number": 6,
                "title": "Weak Points and Strong",
                "summary": "Impose your will rather than reacting; be subtle and formless like water, avoiding what is strong and striking what is weak.",
                "content": (
                    "Whoever arrives first at the field of battle awaits the enemy rested and fresh; whoever arrives late rushes into combat "
                    "exhausted. Therefore, the clever combatant imposes his will on the enemy and refuses to let the enemy's will be imposed on him. "
                    "By offering apparent advantage or threatening what the enemy must defend, he forces the opponent to move.\n\n"
                    "Concentrate your own force into a single point while forcing the enemy to divide across ten vulnerable fronts; then your "
                    "many strike their few. Conceal your intentions so deeply that you reach complete formlessness, leaving enemy spies unable "
                    "to deduce where to prepare.\n\n"
                    "Sun Tzu compares military dispositions to water: just as water shapes its course according to the ground and flows away "
                    "from high places toward the low, an army avoids what is strong and strikes what is weak, adapting endlessly to win."
                ),
            },
        ],
        "catalog": [
            ("A01", 1, "Term", "Five Constant Factors", "Moral Law, Heaven, Earth, the Commander, and Method/Discipline used to forecast victory.", "five factors moral law heaven earth commander discipline"),
            ("A02", 1, "Term", "Deception", "Core principle of projecting weakness when strong and distance when near.", "deception mislead strategy plans"),
            ("A03", 2, "Term", "Swift Economy", "Avoiding prolonged sieges and campaigns that drain state treasuries and morale.", "prolonged war economy logistics swift"),
            ("A04", 3, "Term", "Winning Without Fighting", "Breaking enemy plans and alliances so resistance collapses intact without bloodshed.", "without fighting stratagem intact"),
            ("A05", 3, "Term", "Know Enemy & Self", "Intelligence and self-assessment principle preventing defeat across a hundred battles.", "know enemy yourself intelligence"),
            ("A06", 4, "Term", "Invincible First", "Securing unassailable defense before awaiting enemy mistakes to attack.", "defense invincibility dispositions win first"),
            ("A07", 5, "Term", "Shi (Momentum)", "Combining direct (Zheng) and extraordinary (Qi) moves to create unstoppable force.", "shi momentum energy zheng qi direct indirect"),
            ("A08", 6, "Term", "Formlessness & Water", "Adapting to terrain and enemy gaps by striking weakness and avoiding strength.", "water formlessness weak strong"),
        ],
    },
    {
        "id": "book_rag_systems",
        "slug": "foundations-data-science-rag-systems",
        "title": "Foundations of Data Science & RAG Systems",
        "author": "The Fog Library Technical Press",
        "subtitle": "Course Handbook · Hybrid Retrieval & Grounded Generation",
        "genre": "Data Science & AI",
        "cover_accent": "#284b7a",
        "description": (
            "A practical handbook covering overlapping chunking, SQLite FTS5 BM25 lexical scoring, "
            "dense multilingual embeddings, Reciprocal Rank Fusion, and pre-filter security."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Stage 1", "name": "Chunking & Indexing", "unlock_chapter": 1, "note": "Offset-aware overlapping passages preserve context across boundaries."},
            {"rank": "Stage 2", "name": "Lexical + Vector Search", "unlock_chapter": 3, "note": "BM25 catches exact names while embeddings bridge paraphrases & languages."},
            {"rank": "Stage 3", "name": "RRF & Spoiler Pre-Filter", "unlock_chapter": 5, "note": "Metadata pre-filtering and citations make AI libraries trustworthy."},
        ],
        "suggested_questions": [
            "Why use overlapping chunks in RAG?",
            "How does Reciprocal Rank Fusion combine BM25 and vector scores?",
            "Why must spoiler or access filters run before retrieval?",
            "How does cosine similarity work with normalized embeddings?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Document Parsing and Overlapping Chunking",
                "summary": "Books must be split into chapters and overlapping passage chunks with exact character offsets so citations can highlight the original page.",
                "content": (
                    "Retrieval-Augmented Generation (RAG) begins with how a long book is segmented into searchable units. Indexing an entire "
                    "chapter as one giant vector dilutes specific facts inside broad summaries, while splitting every single sentence loses the "
                    "surrounding pronouns and causal context needed to understand who acted and why.\n\n"
                    "A practical balance for book search is overlapping passage chunking—roughly 150 to 220 words per chunk with a 30-to-40-word "
                    "overlap between consecutive chunks. Overlap ensures that an important claim straddling a boundary appears intact inside at "
                    "least one passage, while preferring sentence boundaries keeps retrieved excerpts readable.\n\n"
                    "Storing exact character offsets (char_start and char_end) alongside each chunk unlocks a major UX upgrade: when a reader "
                    "clicks a citation such as [C1], the frontend can open the exact chapter and highlight the precise quoted span directly "
                    "on the page rather than making the user hunt through thousands of words."
                ),
            },
            {
                "number": 2,
                "title": "Lexical Retrieval and BM25 Scoring",
                "summary": "SQLite FTS5 provides fast BM25 keyword ranking that excels on proper nouns, codes, and exact terms, provided queries are sanitized.",
                "content": (
                    "Exact lexical search remains indispensable even in modern neural retrieval systems. Readers frequently search for specific "
                    "character names like Ince Zangwill, artifact codes like 0-08, or exact terminology such as Sequence 9 Seer. Dense "
                    "embeddings sometimes blur rare proper nouns, whereas BM25 rewards exact term matches.\n\n"
                    "BM25 improves on raw TF-IDF in two critical ways: term-frequency saturation (so repeating one word twenty times does not "
                    "unfairly dominate a passage) and document-length normalization (preventing long chunks from beating concise, dense ones). "
                    "SQLite's built-in FTS5 engine implements BM25 natively with Unicode tokenization and diacritic folding.\n\n"
                    "One crucial engineering safeguard is query sanitization. Raw user input containing apostrophes, question marks, parentheses, "
                    "or reserved words like NOT and OR can trigger FTS5 syntax errors. Extracting safe Unicode tokens and joining them cleanly "
                    "ensures lexical retrieval never crashes on punctuation or multilingual input."
                ),
            },
            {
                "number": 3,
                "title": "Dense Embeddings and Cosine Similarity",
                "summary": "Multilingual neural embeddings map meanings into unit vectors so dot products match paraphrases and cross-lingual queries like Khmer.",
                "content": (
                    "Keyword search fails when a reader asks a paraphrased question using words that never appear verbatim in the text, or "
                    "when a reader queries in Khmer over English source notes. Dense embedding models solve this vocabulary mismatch by "
                    "mapping passages and questions into a shared geometric vector space where semantic similarity corresponds to proximity.\n\n"
                    "Multilingual models such as paraphrase-multilingual-MiniLM-L12-v2 encode English, Khmer, and dozens of other languages "
                    "into 384-dimensional vectors. When every chunk vector and query vector is L2-normalized to unit length, cosine similarity "
                    "reduces to a fast matrix-vector dot product that NumPy computes across thousands of passages in milliseconds.\n\n"
                    "Resilient production systems also plan for offline environments: if neural ONNX weights cannot be downloaded or loaded, "
                    "a deterministic TF-IDF plus TruncatedSVD (Latent Semantic Analysis) fallback still preserves dense vector ranking."
                ),
            },
            {
                "number": 4,
                "title": "Hybrid Search and Reciprocal Rank Fusion",
                "summary": "Reciprocal Rank Fusion merges BM25 and dense vector rankings cleanly without brittle score-scale calibration.",
                "content": (
                    "Neither lexical BM25 nor dense semantic search wins every query alone. BM25 dominates exact entities and rare words; "
                    "dense vectors dominate synonyms, conceptual questions, and cross-lingual retrieval. Hybrid search runs both pipelines "
                    "and combines their rankings.\n\n"
                    "Raw BM25 scores (unbounded positive numbers) and cosine similarities (between 0 and 1) live on incompatible scales, making "
                    "naive weighted sums fragile. Reciprocal Rank Fusion (RRF) avoids calibration headaches by fusing ranks instead of raw "
                    "scores: RRF(d) = w_vec / (k + rank_vec(d)) + w_bm25 / (k + rank_bm25(d)), typically with smoothing constant k = 60.\n\n"
                    "Passages that rank near the top in both lexical and semantic retrieval rise decisively to the top, while strong matches "
                    "from either signal alone still surface gracefully."
                ),
            },
            {
                "number": 5,
                "title": "Grounded Generation, Citations, and Pre-Filter Security",
                "summary": "Access and spoiler rules must execute before retrieval, and every LLM claim must stay grounded in cited passages.",
                "content": (
                    "The most common security and spoiler failure in naive RAG pipelines is post-filtering: retrieving the top five chunks "
                    "from the entire database and only later hiding restricted chapters. Post-filtering breaks recall—because all five slots "
                    "may be wasted on locked future chapters—and risks leaking future facts in metadata.\n\n"
                    "Correct architecture enforces metadata pre-filtering at the SQL layer before BM25 or cosine similarity scores a single "
                    "vector: only chunks satisfying book_id, chapter_id, and chapter_number <= current_chapter enter the candidate pool. "
                    "Transparency metrics then report exactly how many chunks were open versus held back.\n\n"
                    "Finally, the generation prompt binds the language model to cite passage IDs such as [C1] and admit ignorance whenever "
                    "evidence is absent—paired with an extractive fallback synthesizer so the library remains reliable even with no LLM online."
                ),
            },
        ],
        "catalog": [
            ("D01", 1, "Term", "Overlapping Chunking", "Splitting chapters into ~180-word spans with ~35-word overlap and exact character offsets.", "chunk overlap char_start char_end span"),
            ("D02", 2, "Term", "BM25", "Probabilistic lexical ranking with term-frequency saturation and length normalization.", "bm25 lexical keyword fts5"),
            ("D03", 2, "Term", "FTS5 Sanitization", "Tokenizing and quoting user queries so punctuation never triggers SQLite FTS5 syntax errors.", "fts5 sanitize query sql"),
            ("D04", 3, "Term", "Cosine Similarity", "Dot product of L2-normalized dense embeddings measuring semantic proximity.", "cosine similarity vector embedding dot product"),
            ("D05", 3, "Term", "Multilingual Embeddings", "Shared vector space enabling cross-lingual retrieval across English and Khmer.", "multilingual khmer minilm embedding"),
            ("D06", 4, "Term", "Reciprocal Rank Fusion (RRF)", "Rank-based fusion combining vector and BM25 rankings without brittle score normalization.", "rrf reciprocal rank fusion hybrid"),
            ("D07", 5, "Term", "Metadata Pre-Filtering", "Enforcing spoiler and scope filters before scoring so locked chapters never enter context.", "pre-filter spoiler security access control"),
            ("D08", 5, "Term", "Grounded Citation", "Binding generated claims to clickable [C1]..[Ck] passage IDs and extractive fallback.", "citation grounded hallucination extractive"),
        ],
    },
]


def seed_database(conn: sqlite3.Connection, force: bool = False) -> bool:
    all_books = SEED_BOOKS + EXTRA_SEED_BOOKS
    existing_ids = {r["id"] for r in conn.execute("SELECT id FROM books").fetchall()}
    to_seed = all_books if force else [b for b in all_books if b["id"] not in existing_ids]
    if not to_seed:
        return False

    now = utc_now_iso()
    for book in to_seed:
        if force and book["id"] in existing_ids:
            conn.execute("DELETE FROM chunks_fts WHERE book_id = ?", (book["id"],))
        conn.execute(
            """
            INSERT OR REPLACE INTO books (
                id, slug, title, author, subtitle, genre, cover_accent, description,
                is_seed, has_pathway, pathway_json, suggested_questions_json,
                default_bookmark, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                book["id"],
                book["slug"],
                book["title"],
                book["author"],
                book["subtitle"],
                book["genre"],
                book["cover_accent"],
                book["description"],
                1 if book["has_pathway"] else 0,
                json.dumps(book["pathway"]),
                json.dumps(book["suggested_questions"]),
                book["default_bookmark"],
                now,
            ),
        )

        for chap in book["chapters"]:
            chap_id = f"{book['id']}_ch{chap['number']}"
            words = len(chap["content"].split())
            conn.execute(
                """
                INSERT OR REPLACE INTO chapters (
                    id, book_id, chapter_number, title, summary, content, word_count, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chap_id,
                    book["id"],
                    chap["number"],
                    chap["title"],
                    chap["summary"],
                    chap["content"],
                    words,
                    now,
                ),
            )
            index_chapter_chunks(
                conn,
                book_id=book["id"],
                chapter_id=chap_id,
                chapter_number=chap["number"],
                chapter_title=chap["title"],
                content=chap["content"],
                embed_now=False,
            )

        conn.execute("DELETE FROM catalog_entries WHERE book_id = ?", (book["id"],))
        for code, unlock_ch, entry_type, title, desc, keywords in book["catalog"]:
            conn.execute(
                """
                INSERT INTO catalog_entries (
                    id, code, book_id, unlock_chapter, entry_type, title, description, keywords
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"cat_{book['id']}_{code}",
                    code,
                    book["id"],
                    unlock_ch,
                    entry_type,
                    title,
                    desc,
                    keywords,
                ),
            )

    embedding_engine.ensure_corpus_embeddings(conn, force_reembed=True)
    return True
