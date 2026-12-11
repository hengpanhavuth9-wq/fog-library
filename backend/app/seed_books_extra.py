"""Eight additional multi-chapter books for The Fog Library (12 total seeded books)."""

from __future__ import annotations

EXTRA_SEED_BOOKS = [
    {
        "id": "book_sherlock",
        "slug": "adventures-of-sherlock-holmes",
        "title": "The Adventures of Sherlock Holmes",
        "author": "Arthur Conan Doyle",
        "subtitle": "Casebook Edition · Detective Mystery",
        "genre": "Detective Mystery",
        "cover_accent": "#5b3a29",
        "description": (
            "Six classic Baker Street investigations narrated by Dr. John Watson, showcasing Sherlock "
            "Holmes's forensic observation, deductive reasoning, and disguises across Victorian London."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Case I", "name": "A Scandal in Bohemia", "unlock_chapter": 1, "note": "Irene Adler outsmarts Holmes over a royal photograph."},
            {"rank": "Case II–III", "name": "London Mysteries", "unlock_chapter": 3, "note": "The Red-Headed League tunnel and Hosmer Angel's deception."},
            {"rank": "Case IV–VI", "name": "Darker Investigations", "unlock_chapter": 6, "note": "Boscombe Valley, the KKK's five orange pips, and the speckled band."},
        ],
        "suggested_questions": [
            "Why does Sherlock Holmes call Irene Adler 'the woman'?",
            "What was the real purpose of the Red-Headed League?",
            "How did Dr. Grimesby Roylott commit murder in The Speckled Band?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "A Scandal in Bohemia",
                "summary": "The King of Bohemia hires Holmes to recover a compromising photograph from opera singer Irene Adler, who outmaneuvers the detective.",
                "content": (
                    "To Sherlock Holmes, Irene Adler is always 'the woman.' When the masked King of Bohemia arrives at 221B Baker Street "
                    "in panic over his impending marriage to a Scandinavian princess, he asks Holmes to retrieve a cabinet photograph showing "
                    "him alongside Adler—an American contralto and former prima donna of the Warsaw Imperial Opera.\n\n"
                    "Disguised first as an out-of-work groom and then as an amiable clergyman, Holmes stages a street scuffle outside Briony "
                    "Lodge and tosses a plumber's smoke rocket into Adler's sitting room. Knowing that in a fire alarm a woman instinctively "
                    "rushes to save her most prized possession, Holmes watches her glance reveal the sliding panel hiding the photograph.\n\n"
                    "Yet when Holmes, Watson, and the King return the next morning to claim it, the house is empty. On the desk sits a letter "
                    "addressed to Sherlock Holmes: Adler had suspected his disguise, followed him back to Baker Street dressed as a young man, "
                    "and fled England with her new husband Godfrey Norton—keeping the photograph solely as insurance against royal retaliation."
                ),
            },
            {
                "number": 2,
                "title": "The Red-Headed League",
                "summary": "Pawnbroker Jabez Wilson is paid four pounds a week to copy the Encyclopaedia Britannica simply to lure him out of his shop while thieves tunnel into a bank.",
                "content": (
                    "Jabez Wilson, a stout red-haired pawnbroker from Coburg Square, visits Baker Street with an absurd grievance. His energetic "
                    "assistant Vincent Spaulding—who works for half wages and spends hours developing photographs in the cellar—urged him to "
                    "apply to the Red-Headed League, an eccentric foundation offering four pounds a week to copy the Encyclopaedia Britannica.\n\n"
                    "For eight weeks Wilson sat in a bare office on Pope's Court writing entries from A to B until a notice pinned to the locked "
                    "door announced the League had been dissolved. Holmes immediately inspects Spaulding's trousers, taps the pavement in front "
                    "of the pawnshop with his walking stick, and deduces the scheme in minutes.\n\n"
                    "That night, Holmes, Watson, Inspector Jones, and bank director Merryweather lie in wait inside the dark vault of the City "
                    "and Suburban Bank, directly behind Wilson's shop. When John Clay—alias Vincent Spaulding—emerges from the cellar tunnel "
                    "into the French gold reserve, Holmes captures the notorious criminal red-handed."
                ),
            },
            {
                "number": 3,
                "title": "A Case of Identity",
                "summary": "Mary Sutherland's fiancé vanishes on their wedding morning; Holmes uncovers that her own stepfather invented the suitor to keep her inheritance.",
                "content": (
                    "Miss Mary Sutherland, a shortsighted typist with a comfortable independent income left by her uncle, seeks Holmes's help "
                    "when her attentive fiancé, Hosmer Angel, mysteriously disappears from the cab before their wedding ceremony at St. Saviour's.\n\n"
                    "Comparing Hosmer Angel's strange typewritten love letters—typed even down to the signature—with a letter received from Mary's "
                    "stepfather James Windibank, Holmes spots identical worn defects in the typewriter keys: a slurred 'e', a faint tail on the 'r', "
                    "and thirteen other recurring mechanical flaws.\n\n"
                    "Holmes confronts Windibank at Baker Street and exposes the cruel charade. Whenever Mary lived at home, Windibank drew her "
                    "interest income; fearing she would marry and take her money, he wore tinted spectacles and false whiskers to pose as Hosmer "
                    "Angel himself, breaking her heart to preserve his own household finances."
                ),
            },
            {
                "number": 4,
                "title": "The Boscombe Valley Mystery",
                "summary": "Young James McCarthy stands accused of murdering his father near Boscombe Pool until Holmes traces the crime to Australian blackmail.",
                "content": (
                    "At Hatherley Farm in Herefordshire, landowner Charles McCarthy is found dead beside Boscombe Pool with his head crushed by a "
                    "stone. Because his son James quarreled violently with him moments earlier—and the dying man whispered a cryptic phrase about "
                    "'a rat'—local police arrest James for parricide.\n\n"
                    "Examining the muddy bank around the pool on hands and knees with a magnifying lens, Holmes reconstructs a tall, left-handed, "
                    "limping stranger wearing square-toed boots and smoking Indian cigars. 'A rat' was not an accusation at all, Holmes realizes, "
                    "but the final syllable of 'Ballarat,' a gold-mining town in Australia.\n\n"
                    "Summoned privately, dying neighbor John Turner confesses everything: decades earlier in Australia, McCarthy had witnessed "
                    "Turner rob a gold convoy and blackmailed him mercilessly ever since. Rather than allow McCarthy to force their innocent "
                    "children into marriage, Turner struck him down—signing a full confession to free James while Holmes spares Turner public shame."
                ),
            },
            {
                "number": 5,
                "title": "The Five Orange Pips",
                "summary": "John Openshaw receives an envelope holding five dried orange seeds marked 'K.K.K.', warning of a trans-Atlantic vendetta.",
                "content": (
                    "During a howling September gale, young John Openshaw arrives at Baker Street clutching a plain envelope stamped 'Pondicherry' "
                    "containing five dried orange pips and the letters 'K.K.K.' Years earlier, his uncle Elias—a former Confederate colonel from "
                    "Florida—received a similar envelope and died soon after; John's father received one next and perished in a chalk pit.\n\n"
                    "Consulting his encyclopedias, Holmes identifies the Ku Klux Klan, whose secret warning of five orange pips demands either "
                    "the return of incriminating ledger papers or certain death. Holmes sends Openshaw hurrying home to surrender the brass box "
                    "documents, but the young man never arrives—his body is pulled from the Thames near Waterloo Bridge.\n\n"
                    "Furious that a client died under his watch, Holmes traces maritime shipping logs to identify the American barque Lone Star "
                    "and cables the Savannah police—posting a grim envelope of five orange pips to Captain James Calhoun before the Atlantic storm "
                    "claims the vessel forever."
                ),
            },
            {
                "number": 6,
                "title": "The Adventure of the Speckled Band",
                "summary": "Helen Stoner fears the mysterious whistle and clanging metal that killed her sister Julia; Holmes uncovers a venomous snake sent through a dummy ventilator.",
                "content": (
                    "Terrified Helen Stoner arrives early at Baker Street in torn mourning clothes. Two years ago, her twin sister Julia died in "
                    "agony days before her wedding, crying out 'The speckled band!' after hearing a low whistle and a metallic clang in the night. "
                    "Now their violent stepfather, Dr. Grimesby Roylott of Stoke Moran, has forced Helen to sleep in Julia's old bedroom.\n\n"
                    "Inspecting Stoke Moran in secret with Watson, Holmes notices three decisive clues: a bell-rope hanging beside a bed bolted "
                    "to the floor, a ventilator cut not to the outside air but into Roylott's adjoining room, and a small saucer of milk sitting "
                    "atop an iron safe.\n\n"
                    "Keeping silent vigil in the dark bedroom that night, Holmes hears the faint hiss of steam and strikes furiously with his "
                    "cane when a yellow, diamond-spotted swamp adder glides down the bell-rope. Driven back through the ventilator, the enraged "
                    "serpent coils around Roylott's brow and deals the killer the exact death he had engineered for his stepdaughters."
                ),
            },
        ],
        "catalog": [
            ("S01", 1, "Person", "Sherlock Holmes", "Consulting detective of 221B Baker Street relying on forensic observation and deduction.", "sherlock holmes detective baker street"),
            ("S02", 1, "Person", "Dr. John Watson", "Army surgeon, Holmes's loyal friend, and chronicler of his cases.", "watson doctor narrator friend"),
            ("S03", 1, "Person", "Irene Adler", "Opera singer who outwits Holmes in A Scandal in Bohemia, forever known to him as 'the woman'.", "irene adler bohemia photograph"),
            ("S04", 2, "Person", "John Clay", "Notorious thief who posed as Vincent Spaulding to tunnel beneath a pawnshop into a bank vault.", "john clay spaulding red headed league tunnel"),
            ("S05", 5, "Term", "Five Orange Pips", "K.K.K. warning token demanding compliance or signaling impending assassination.", "orange pips kkk openshaw"),
            ("S06", 6, "Object", "Swamp Adder", "Venomous Indian snake trained by Dr. Roylott to crawl through a dummy ventilator down a bell-rope.", "speckled band snake ventilator roylott"),
        ],
    },
    {
        "id": "book_meditations",
        "slug": "meditations-marcus-aurelius",
        "title": "Meditations",
        "author": "Marcus Aurelius",
        "subtitle": "Stoic Philosophy · Personal Journal of a Roman Emperor",
        "genre": "Philosophy",
        "cover_accent": "#4a5d73",
        "description": (
            "Private Stoic notebooks written on the Roman frontier by Emperor Marcus Aurelius, reflecting "
            "on self-mastery, mortality, duty, and preserving inner calm amidst chaos."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Book I", "name": "Gratitude & Lineage", "unlock_chapter": 1, "note": "Honoring teachers, family, and character traits."},
            {"rank": "Book II–IV", "name": "The Inner Citadel", "unlock_chapter": 3, "note": "Separating external events from our own judgments."},
            {"rank": "Book V–XII", "name": "Duty & Impermanence", "unlock_chapter": 5, "note": "Acting for the common good before time vanishes."},
        ],
        "suggested_questions": [
            "How does Marcus Aurelius advise dealing with difficult people in the morning?",
            "What is the Inner Citadel in Stoic thought?",
            "Why does Marcus reflect so often on impermanence and death?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Debts and Gratitude",
                "summary": "Marcus catalogs every virtue he inherited from his grandfather, parents, tutors, and adoptive father Antoninus Pius.",
                "content": (
                    "Before writing a single rule of Stoic endurance, Marcus Aurelius begins his private notebooks with gratitude. From his "
                    "grandfather Verus he learned courtesy and an even temper; from the memory of his biological father, modesty and courage; "
                    "and from his mother, generosity, piety, and simplicity of living far removed from imperial luxury.\n\n"
                    "To his tutor Rusticus he owes the realization that his character needed correction—learning to avoid theatrical rhetoric, "
                    "read carefully without skimming, and reconcile swiftly with anyone who offended him. From Maximus he learned cheerfulness "
                    "during illness and the dignity of never pretending.\n\n"
                    "Above all stands his adoptive father, Emperor Antoninus Pius, who taught him steady endurance in council, indifference to "
                    "flattery, thrift with public funds, and the ability to act firmly without arrogance or superstition."
                ),
            },
            {
                "number": 2,
                "title": "Morning Discipline",
                "summary": "Start each dawn expecting ungrateful or meddling people, remembering that all humans share reason and cooperation.",
                "content": (
                    "Begin the morning by saying to thyself: I shall meet with the busybody, the ungrateful, arrogant, deceitful, envious, "
                    "unsocial. All these things happen to them by reason of their ignorance of what is good and evil. Because Marcus understands "
                    "that no one truly harms his ruling reason without his own consent, anger becomes pointless.\n\n"
                    "We are made for cooperation, like feet, like hands, like eyelids, like the rows of the upper and lower teeth. To act "
                    "against one another is contrary to nature; and it is acting against one another to be vexed and to turn away.\n\n"
                    "When reluctant to leave a warm bed at dawn, Marcus reminds himself: were you born only to huddle beneath blankets and feel "
                    "pleasant, or to do the work of a human being just as birds, bees, and vines fulfill their nature?"
                ),
            },
            {
                "number": 3,
                "title": "The Inner Citadel",
                "summary": "External events cannot touch the soul; retreat inward whenever needed by stripping away dramatic judgments.",
                "content": (
                    "Men seek retreats for themselves—houses in the country, seashores, and mountains—yet nowhere can a person find a quieter "
                    "or more untroubled retreat than in his own soul. Simply by turning inward and renewing basic principles, you immediately "
                    "step back into serenity.\n\n"
                    "If you are distressed by anything external, the pain is not due to the thing itself, but to your estimate of it; and this "
                    "you have the power to revoke at any moment. Strip a sensation down to its plain material parts: fine wine is fermented "
                    "grape juice, purple imperial robes are sheep's wool dyed with shellfish blood, and applause is merely clicking tongues.\n\n"
                    "Our soul becomes dyed with the color of its habitual thoughts. Keep the ruling center unstained by anxiety, resentment, "
                    "or vanity, and external chaos breaks like waves against an immovable headland."
                ),
            },
            {
                "number": 4,
                "title": "Fate and Impermanence",
                "summary": "Time is a river sweeping empires away; accept what the universe assigns and live fully in the brief present.",
                "content": (
                    "Time is a sort of river of passing events, and strong is its current; no sooner is a thing brought to sight than it is "
                    "swept by and another takes its place, and this too will be swept away. Great conquerors like Alexander of Macedon and his "
                    "mule driver were brought to the exact same dust.\n\n"
                    "Think not of your whole lifetime in bulk, lest the weight of anticipated troubles crush you. Instead ask of each present "
                    "moment: what is unbearable in this single task right now? Nothing that happens is outside what human nature can endure.\n\n"
                    "Love only what happens to you and is spun into the thread of your destiny. What could suit you better? Live each action "
                    "as though it were your last—free of hypocrisy, self-pity, or distraction."
                ),
            },
            {
                "number": 5,
                "title": "Duty to the Common Good",
                "summary": "The obstacle to action advances action; what is not good for the beehive cannot be good for the bee.",
                "content": (
                    "That which is not good for the swarm is not good for the bee. Throughout his campaigns along the Danube frontier, Marcus "
                    "reminds himself that private peace never justifies abandoning civic responsibility. Waste no more time arguing about what "
                    "a good man should be—be one.\n\n"
                    "Even setbacks become raw fuel when approached rightly: the mind adapts and converts every hindrance to its own purpose. "
                    "The impediment to action advances action; what stands in the way becomes the way.\n\n"
                    "At the end of life, step off the stage gracefully when nature signals the final act, satisfied with having acted justly, "
                    "spoken truth without malice, and served the human community."
                ),
            },
        ],
        "catalog": [
            ("M01", 1, "Person", "Marcus Aurelius", "Roman Emperor and Stoic philosopher who wrote Meditations as private moral reminders.", "marcus aurelius emperor stoic"),
            ("M02", 3, "Term", "The Inner Citadel", "The unassailable ruling mind that remains calm because only judgments, not events, cause distress.", "inner citadel retreat soul judgment"),
            ("M03", 4, "Term", "Impermanence", "Stoic awareness that fame, empires, and life itself pass swiftly like a river.", "river time impermanence death dust"),
            ("M04", 5, "Term", "Common Good", "Stoic civic duty summarized as: what harms the beehive cannot benefit the bee.", "beehive swarm common good duty obstacle way"),
        ],
    },
    {
        "id": "book_prince",
        "slug": "the-prince-machiavelli",
        "title": "The Prince",
        "author": "Niccolò Machiavelli",
        "subtitle": "Renaissance Political Treatise",
        "genre": "Political Philosophy",
        "cover_accent": "#7a2e2e",
        "description": (
            "Machiavelli's unsentimental manual on acquiring and preserving political power, balancing "
            "Fortune and Virtù, fear versus love, and pragmatic statecraft."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Part I", "name": "Principalities & Armies", "unlock_chapter": 1, "note": "Hereditary, mixed, and new states; why mercenaries fail."},
            {"rank": "Part II", "name": "Virtù, Fear & Cunning", "unlock_chapter": 4, "note": "Fox and lion, appearance vs reality, and Fortuna."},
            {"rank": "Part III", "name": "Counsel & Endurance", "unlock_chapter": 5, "note": "Choosing honest advisors and avoiding flatterers."},
        ],
        "suggested_questions": [
            "Is it better to be feared than loved according to Machiavelli?",
            "Why does Machiavelli compare a ruler to both a fox and a lion?",
            "What is the difference between Fortune and Virtu?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Kinds of Principalities",
                "summary": "States are republics or principalities; newly conquered territories prove hardest to hold unless a ruler settles there or respects local customs.",
                "content": (
                    "All states that have held power over people are either republics or principalities. Hereditary principalities accustomed "
                    "to one ruling family are easiest to govern because ordinary prudence preserves ancestral habits. New and mixed states, "
                    "however, provoke resistance from those who hoped for better under a new master and those harmed by the conquest.\n\n"
                    "When a conquered province shares language and customs, leaving its laws and taxes intact keeps peace; when customs differ, "
                    "a ruler must reside in person or establish small colonies rather than relying on costly garrisons.\n\n"
                    "Crucially, Machiavelli warns against mercenary and auxiliary armies: mercenaries are disunited, ambitious, and cowardly "
                    "in true danger because they fight only for pay, whereas auxiliaries belong to a stronger ally who may turn on you."
                ),
            },
            {
                "number": 2,
                "title": "Fortune and Virtù",
                "summary": "Fortune governs half our actions like a raging river, yet disciplined Virtù builds dikes in calm seasons to withstand crisis.",
                "content": (
                    "Rulers who rise solely by luck or another's favor—like Cesare Borgia through Pope Alexander VI—rise swiftly yet stand on "
                    "fragile foundations unless they possess extraordinary Virtù: strategic skill, boldness, and adaptability. Leaders who rely "
                    "on their own arms and foresight, like Moses, Cyrus, and Romulus, endure far longer.\n\n"
                    "Machiavelli compares Fortune (Fortuna) to a raging winter river that floods plains, topples trees, and tears away buildings "
                    "when unchecked. Yet during quiet dry months, wise leaders build strong embankments and drainage channels so the next flood "
                    "is directed harmlessly.\n\n"
                    "Fortune controls roughly half our actions, leaving the other half—our preparation, flexibility, and courage—to our own agency."
                ),
            },
            {
                "number": 3,
                "title": "Cruelty and Mercy",
                "summary": "A ruler should wish to be both loved and feared, but since the two rarely coexist safely, fear is more reliable—provided hatred is avoided.",
                "content": (
                    "Every prince ought to desire to be considered merciful rather than cruel, yet misplaced mercy that permits disorder and "
                    "bloodshed harms far more citizens than decisive severity. If necessary harshness is executed all at once at the start of "
                    "a reign, subjects feel secure afterward; lingering, repeated cruelties breed permanent hatred.\n\n"
                    "Asked whether it is better to be loved than feared, Machiavelli answers that one should wish to be both, but because it is "
                    "difficult to combine them, it is much safer to be feared than loved when one must choose. People break bonds of gratitude "
                    "whenever self-interest tempts them, whereas fear of punishment restrains reliably.\n\n"
                    "Still, a prince must avoid being hated: never seize citizens' property or dishonor their families, for men forget the death "
                    "of a father sooner than the loss of their patrimony."
                ),
            },
            {
                "number": 4,
                "title": "The Fox and the Lion",
                "summary": "Because rulers cannot survive purely by law in a treacherous world, they must imitate both the lion's strength and the fox's cunning.",
                "content": (
                    "There are two ways of contending: one by laws, which belongs to human beings, and the other by force, which belongs to "
                    "beasts. Because the first often proves insufficient against ruthless rivals, a ruler must know how to employ both the beast "
                    "and the man.\n\n"
                    "Specifically, a prince must imitate the lion and the fox: the lion cannot protect himself from hidden traps, and the fox "
                    "cannot defend himself against wolves. One must therefore be a fox to recognize traps, and a lion to frighten wolves.\n\n"
                    "In public life, subjects judge largely by appearances and outcomes rather than hidden motives: if a ruler preserves the "
                    "state and protects stability, the means employed will be judged honorable by the multitude."
                ),
            },
            {
                "number": 5,
                "title": "Avoiding Flatterers",
                "summary": "Court flatterers destroy honest judgment; a wise leader empowers a small circle of candid counselors to speak truth when asked.",
                "content": (
                    "Courts swarm with flatterers because people take pleasure in their own accomplishments and deceive themselves easily. Yet "
                    "if everyone feels free to contradict a ruler, respect evaporates—creating a dilemma between blindness and anarchy.\n\n"
                    "Machiavelli solves this cleanly: choose a small council of wise, trustworthy advisors and grant them alone total freedom to "
                    "speak the plain truth, but only on matters the ruler explicitly asks about. Outside that council, listen patiently, make "
                    "your own decisions firmly, and never let ministers dictate policy.\n\n"
                    "Finally, judge a minister by whether he thinks more of his own profit than of the state; reward faithful servants generously "
                    "so they share a stake in the realm's stability."
                ),
            },
        ],
        "catalog": [
            ("P01", 2, "Term", "Virtù", "Machiavellian vigor, foresight, and strategic adaptability rather than conventional moral goodness.", "virtu skill courage adaptability"),
            ("P02", 2, "Term", "Fortuna", "Unpredictable circumstance compared to a flooding river that preparation can channel.", "fortuna fortune river luck"),
            ("P03", 4, "Term", "Fox and Lion", "Dual metaphor: cunning to detect traps (fox) and raw force to deter predators (lion).", "fox lion traps wolves cunning"),
            ("P04", 5, "Term", "Council of Candor", "Restricted circle of trusted advisors permitted to tell the prince blunt truths when asked.", "flatterers advisors counsel truth"),
        ],
    },
    {
        "id": "book_pride",
        "slug": "pride-and-prejudice",
        "title": "Pride and Prejudice",
        "author": "Jane Austen",
        "subtitle": "Annotated Study Edition · Classic Literature",
        "genre": "Classic Literature",
        "cover_accent": "#9e4b6c",
        "description": (
            "Elizabeth Bennet and Fitzwilliam Darcy navigate Regency society, sharp wit, family "
            "embarrassments, and their own blind spots before discovering genuine mutual respect."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Vol. I", "name": "First Impressions", "unlock_chapter": 2, "note": "Netherfield arrives; Darcy snubs Elizabeth at the Meryton ball."},
            {"rank": "Vol. II", "name": "Hunsford & Truth", "unlock_chapter": 4, "note": "Darcy's disastrous proposal and his clarifying letter."},
            {"rank": "Vol. III", "name": "Pemberley & Resolution", "unlock_chapter": 6, "note": "Pemberley's grace, Lydia's crisis, and mutual humility."},
        ],
        "suggested_questions": [
            "Why does Elizabeth reject Darcy's first proposal?",
            "What does Darcy explain in his letter after Rosings?",
            "How does visiting Pemberley change Elizabeth's view of Darcy?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Arrival at Netherfield",
                "summary": "Wealthy, amiable Charles Bingley leases Netherfield Park, sparking Mrs. Bennet's campaign to marry off her five daughters.",
                "content": (
                    "It is a truth universally acknowledged, that a single man in possession of a good fortune, must be in want of a wife. "
                    "When news spreads across Hertfordshire that young, affable Mr. Charles Bingley—possessor of four or five thousand pounds "
                    "a year—has leased Netherfield Park, Mrs. Bennet immediately presses her sarcastic husband to pay a formal visit.\n\n"
                    "The Bennet estate of Longbourn is legally entailed to a distant male cousin, leaving the five sisters—gentle Jane, spirited "
                    "and sharp-eyed Elizabeth, bookish Mary, impulsive Kitty, and flirtatious Lydia—facing financial precarity if their father "
                    "dies before they marry.\n\n"
                    "Bingley arrives accompanied by his haughty sisters and his intensely reserved friend Fitzwilliam Darcy of Pemberley, whose "
                    "ten thousand a year initially dazzles the neighborhood until his cold demeanor alienates everyone."
                ),
            },
            {
                "number": 2,
                "title": "The Meryton Assembly",
                "summary": "At the local ball, Bingley warms to Jane while Darcy insults Elizabeth within earshot, locking both into mutual prejudice.",
                "content": (
                    "At the crowded Meryton assembly ball, Charles Bingley dances twice with the eldest sister Jane Bennet and charms the room "
                    "with open warmth. Fitzwilliam Darcy, by contrast, refuses to dance outside his small party and speaks barely a word to "
                    "local families, earning a reputation for intolerable arrogance.\n\n"
                    "When Bingley urges him to ask Elizabeth Bennet—sitting idle for lack of partners—Darcy glances coldly across the floor "
                    "and remarks within her hearing: 'She is tolerable; but not handsome enough to tempt me.' Stung yet amused, Elizabeth turns "
                    "the slight into a lively anecdote among friends.\n\n"
                    "Yet weeks later at Netherfield, when Jane falls ill in the rain and Elizabeth walks three miles through mud to nurse her, "
                    "Darcy begins noticing the fine expression of her dark eyes and fearless wit—even as Elizabeth remains convinced of his pride."
                ),
            },
            {
                "number": 3,
                "title": "Mr. Collins and Wickham",
                "summary": "Pompous cousin Mr. Collins proposes and is refused, while charming militia officer George Wickham poisons Elizabeth against Darcy.",
                "content": (
                    "Two newcomers complicate Longbourn. First arrives pompous clergyman Mr. Collins, heir to the Longbourn entail, who boasts "
                    "incessantly of his patroness Lady Catherine de Bourgh and delivers a rehearsed, condescending proposal to Elizabeth—which "
                    "she firmly rejects, leaving her practical friend Charlotte Lucas to accept him instead.\n\n"
                    "Meanwhile, handsome militia officer George Wickham captivates Meryton and confides to Elizabeth a fabricated grievance: "
                    "claiming that Darcy cheated him out of a promised church living out of pure spite. Already prejudiced against Darcy, "
                    "Elizabeth believes Wickham completely.\n\n"
                    "Soon after, Bingley abruptly leaves Netherfield for London on the advice of Darcy and his sisters, leaving Jane quietly "
                    "heartbroken and deepening Elizabeth's resentment."
                ),
            },
            {
                "number": 4,
                "title": "First Proposal at Rosings",
                "summary": "In Kent, Darcy surprises Elizabeth with an ardent yet insulting proposal; her fierce refusal prompts a revealing letter.",
                "content": (
                    "Visiting Charlotte in Kent, Elizabeth encounters Darcy again at Rosings Park, the grand estate of his aunt Lady Catherine. "
                    "To her astonishment, Darcy calls at the parsonage and confesses an ardent passion—yet spends half his proposal stressing "
                    "her family's inferiority and the struggle against his own better judgment.\n\n"
                    "Infuriated, Elizabeth rejects him outright, accusing him of ruining Jane's happiness with Bingley and mistreating Wickham. "
                    "'Had you behaved in a more gentlemanlike manner,' she declares, she might have felt regret; as it stands, he is the last man "
                    "in the world she could ever marry.\n\n"
                    "The next morning, Darcy hands her a calm, devastating letter: he admits separating Bingley from Jane because Jane's shyness "
                    "looked like indifference, and reveals that Wickham squandered a generous cash settlement before attempting to elope with "
                    "Darcy's fifteen-year-old sister Georgiana for her fortune. Reading it twice, Elizabeth realizes she has been blind."
                ),
            },
            {
                "number": 5,
                "title": "Visit to Pemberley",
                "summary": "Touring Darcy's Derbyshire estate, Elizabeth hears his servants' praise and meets a noticeably humbled Darcy—before news of Lydia's elopement strikes.",
                "content": (
                    "Touring Derbyshire with her sensible Aunt and Uncle Gardiner, Elizabeth agrees to visit Pemberley House after confirming "
                    "Darcy is away. The estate's natural grace and the housekeeper Mrs. Reynolds's warm praise—describing Darcy as the best "
                    "landlord and kindest brother—reveal a gentler side of his character.\n\n"
                    "When Darcy returns unexpectedly early, his manner is transformed: courteous, attentive, welcoming the Gardiners warmly, "
                    "and introducing his shy sister Georgiana without a trace of condescension.\n\n"
                    "Just as reconciliation blossoms, catastrophic letters arrive from Longbourn: fifteen-year-old Lydia has eloped to London "
                    "with George Wickham, threatening the entire Bennet family with social ruin. Elizabeth returns home in despair, assuming "
                    "Darcy will never associate with her disgraced family again."
                ),
            },
            {
                "number": 6,
                "title": "Understanding and Resolution",
                "summary": "Darcy secretly rescues Lydia by paying Wickham to marry her, Bingley returns to Jane, and Darcy and Elizabeth unite as equals.",
                "content": (
                    "Against all expectation, Lydia and Wickham are located in London and married under generous financial terms. Only through "
                    "Lydia's accidental slip—and a confidential letter from Aunt Gardiner—does Elizabeth learn the astonishing truth: Darcy "
                    "tracked down the runaways himself, cleared Wickham's gambling debts, and funded the marriage commission solely out of love "
                    "for Elizabeth.\n\n"
                    "Soon Bingley returns to Netherfield with Darcy's blessing and wins Jane's joyous acceptance. When imperious Lady Catherine "
                    "storms into Longbourn to forbid Elizabeth from accepting Darcy, Elizabeth's spirited defiance inadvertently signals to Darcy "
                    "that her feelings have changed.\n\n"
                    "Walking together down the Hertfordshire lanes, both confess their past pride and prejudice—Darcy grateful that her sharp "
                    "rebuke taught him humility, and Elizabeth cherishing a partnership built on wit, honesty, and respect."
                ),
            },
        ],
        "catalog": [
            ("PR01", 1, "Person", "Elizabeth Bennet", "Sharp-witted second Bennet daughter who learns to look past initial prejudice.", "elizabeth bennet lizzy wit prejudice"),
            ("PR02", 1, "Person", "Fitzwilliam Darcy", "Wealthy master of Pemberley whose outward pride hides deep integrity and loyalty.", "darcy pemberley pride letter"),
            ("PR03", 3, "Person", "George Wickham", "Charming militia officer who deceives Elizabeth and elopes with Lydia.", "wickham militia elopement georgiana"),
            ("PR04", 5, "Place", "Pemberley", "Darcy's Derbyshire estate whose harmony and loyal staff reflect his true character.", "pemberley estate derbyshire"),
        ],
    },
    {
        "id": "book_time_machine",
        "slug": "the-time-machine-wells",
        "title": "The Time Machine",
        "author": "H. G. Wells",
        "subtitle": "Scientific Romance · Classic Sci-Fi",
        "genre": "Science Fiction",
        "cover_accent": "#2f6b7a",
        "description": (
            "A Victorian inventor rides his brass-and-quartz Time Machine to the year 802,701 AD, "
            "uncovering humanity's split evolution into the surface Eloi and subterranean Morlocks."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "1895", "name": "The Fourth Dimension", "unlock_chapter": 1, "note": "Victorian dinner demonstration of time travel."},
            {"rank": "802,701 AD", "name": "Eloi & Morlocks", "unlock_chapter": 4, "note": "Childlike surface dwellers preyed on by subterranean workers."},
            {"rank": "Far Future", "name": "The Dying Earth", "unlock_chapter": 6, "note": "Thirty million years ahead under a cooling red sun."},
        ],
        "suggested_questions": [
            "How does the Time Traveller explain the Fourth Dimension?",
            "What is the relationship between the Eloi and the Morlocks?",
            "What does the Time Traveller see at the very end of Earth's future?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "The Fourth Dimension",
                "summary": "At a Richmond dinner party, the Time Traveller demonstrates a miniature brass model that vanishes into the fourth dimension.",
                "content": (
                    "Before a skeptical circle of Victorian guests—a Psychologist, a Provincial Mayor, a Medical Man, and the narrator—the Time "
                    "Traveller argues that any real body must have extension in four directions: Length, Breadth, Thickness, and Duration. "
                    "Time, he insists, is simply a fourth dimension along which consciousness moves continuously, and there is no reason a "
                    "machine cannot move forward or backward along it.\n\n"
                    "To silence disbelief, he places a palm-sized brass-and-ivory model on a smoking table, presses a tiny lever, and lets the "
                    "Psychologist touch the starting knob. With a brief shimmer of blurred motion, the miniature machine vanishes completely into "
                    "the future.\n\n"
                    "One week later, guests gather again without their host until the door swings open and the Time Traveller limps in—haggard, "
                    "dust-caked, limping, with torn coat and two withered white flowers—ready to recount his voyage across eight hundred millennia."
                ),
            },
            {
                "number": 2,
                "title": "Arrival in 802,701 AD",
                "summary": "Hurtling through flickering days and nights, the Traveller stops beside a colossal White Sphinx in a lush garden world.",
                "content": (
                    "Seated in the saddle of his full-scale machine of nickel, ivory, and rock crystal, the Traveller pushes the starting lever "
                    "forward. His laboratory melts away as sun and moon streak across the sky like glowing ribbons, buildings rise and crumble "
                    "like mist, and snow alternates with green summers in seconds.\n\n"
                    "Pulling the brake at a dizzying pace, he tumbles onto damp turf beneath a hailstorm in the year 802,701 AD. Towering "
                    "overhead stands a weathered pedestal bearing a colossal White Sphinx carved of marble, overlooking ruined palace halls "
                    "draped in crimson blossoms.\n\n"
                    "Out of the garden step fragile, graceful figures scarcely four feet tall—the Eloi—dressed in bright tunics, laughing "
                    "softly and garlanding him with flowers, seemingly free of toil, disease, or fear."
                ),
            },
            {
                "number": 3,
                "title": "The Eloi and Weena",
                "summary": "The Traveller discovers his machine stolen inside the Sphinx pedestal and befriends Weena after rescuing her from drowning.",
                "content": (
                    "Returning from a fruit banquet in the communal palace, the Time Traveller is struck with terror: his Time Machine has been "
                    "dragged away, its brass grooves leading directly to the bronze doors of the White Sphinx, which remain sealed tight. "
                    "Only after rescuing a young Eloi woman named Weena from a river current—while the other Eloi watch passively—does he gain "
                    "a devoted guide.\n\n"
                    "Observing the Eloi closely, he notices their tiny attention spans, lack of curiosity, and dread of moonless nights. At first "
                    "he assumes humanity solved every material problem through technology and drifted into gentle decadence.\n\n"
                    "Yet peculiar circular well-shafts dotting the valley emit a rhythmic mechanical throb from deep underground, and pale, "
                    "lemur-like shapes scurry through the dark bushes after sunset—hinting that the peaceful surface hides an unseen underworld."
                ),
            },
            {
                "number": 4,
                "title": "Down into the Morlock Wells",
                "summary": "Climbing down a vertical shaft, the Traveller finds industrial machinery and realizes the subterranean Morlocks farm the Eloi as cattle.",
                "content": (
                    "Determined to recover his levers and machine, the Time Traveller climbs down the metallic rungs of a dark air-shaft into "
                    "the subterranean world. Amidst deafening ventilation engines and foul air, pale, nocturnal creatures with large reflective "
                    "eyes swarm around him—the Morlocks.\n\n"
                    "By the flare of a struck match, the horrifying truth of humanity's divergence snaps into focus. Centuries of industrial "
                    "inequality between privileged surface aristocrats and underground laborers hardened into two distinct biological species: "
                    "the fragile Eloi kept soft above ground, and the subterranean Morlocks who still tend the machines.\n\n"
                    "Worse still, the ancient balance inverted long ago—on dark nights without moonlight, the carnivorous Morlocks emerge from "
                    "their wells to hunt and feed upon the helpless Eloi."
                ),
            },
            {
                "number": 5,
                "title": "The Palace of Green Porcelain",
                "summary": "Armed with matches and an iron bar from an ancient museum, the Traveller survives a nocturnal forest ambush, though Weena is lost.",
                "content": (
                    "Seeking tools and shelter, the Traveller marches with Weena toward the Palace of Green Porcelain, a decaying museum of "
                    "human science housing rusted machines, fossil skeletons, and—most crucially—sealed tins of camphor and matches. Armed "
                    "with an iron lever snapped from an exhibit, he plans to force open the Sphinx.\n\n"
                    "Trapped in a dark forest during the return march, Morlocks close in from every side. When his campfire sparks a roaring "
                    "forest blaze, the blind, light-fearing creatures scatter in panic, yet in the smoky confusion Weena vanishes into the night.\n\n"
                    "Reaching the White Sphinx at dawn, the Traveller finds its bronze doors miraculously ajar—a trap baited with his own Time "
                    "Machine. Sprinting inside as the doors slam shut, he fights off clutching hands in the pitch black and yanks the lever "
                    "forward just in time."
                ),
            },
            {
                "number": 6,
                "title": "The Dying Earth",
                "summary": "Jumping thirty million years onward, the Traveller sees giant crabs under a huge red sun, then returns briefly before vanishing into time.",
                "content": (
                    "Fleeing the Morlocks in blind haste, the Time Traveller accelerates millions of years forward until the Earth stops turning "
                    "altogether. Thirty million years hence, beneath a huge, motionless crimson sun and bitter freezing twilight, the ocean laps "
                    "silently against desolate lichen-covered beaches.\n\n"
                    "No humans, Eloi, or Morlocks remain—only monstrous crab-like creatures and a dark football-sized tentacled thing flopping "
                    "on an ink-black sea during a total solar eclipse. Shivering in cosmic silence, he reverses the lever back to 1895.\n\n"
                    "The very next day after finishing his story, he packs a knapsack and camera and vanishes once more into his laboratory. "
                    "Three years later he has never returned, leaving only Weena's two strange white flowers as proof that kindness survived "
                    "even at the twilight of the human race."
                ),
            },
        ],
        "catalog": [
            ("TM01", 1, "Person", "The Time Traveller", "Victorian scientist who builds a fourth-dimensional machine to explore the distant future.", "time traveller inventor fourth dimension"),
            ("TM02", 2, "People", "The Eloi", "Fragile, childlike surface descendants of the leisure class in 802,701 AD.", "eloi surface weena"),
            ("TM03", 4, "People", "The Morlocks", "Subterranean nocturnal descendants of industrial workers who tend machines and hunt the Eloi.", "morlocks underground wells nocturnal"),
            ("TM04", 5, "Place", "Palace of Green Porcelain", "Ruined museum of ancient science where the Traveller finds camphor, matches, and an iron bar.", "palace green porcelain museum matches"),
        ],
    },
    {
        "id": "book_dorian",
        "slug": "picture-of-dorian-gray",
        "title": "The Picture of Dorian Gray",
        "author": "Oscar Wilde",
        "subtitle": "Annotated Edition · Gothic Fiction",
        "genre": "Gothic Fiction",
        "cover_accent": "#6a3a6d",
        "description": (
            "Dorian Gray trades his soul for eternal youth while a hidden oil portrait painted by "
            "Basil Hallward absorbs every scar of his vanity, cruelty, and corruption."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Ch. 1–2", "name": "The Bargain", "unlock_chapter": 2, "note": "Basil paints Dorian; Lord Henry awakens vanity."},
            {"rank": "Ch. 3–4", "name": "The Portrait Alters", "unlock_chapter": 4, "note": "Sibyl Vane's tragedy and locking the canvas in the attic."},
            {"rank": "Ch. 5", "name": "The Knife", "unlock_chapter": 5, "note": "Destroying the portrait destroys Dorian himself."},
        ],
        "suggested_questions": [
            "What wish does Dorian Gray make when he sees Basil's finished portrait?",
            "How does the portrait change after Sibyl Vane's death?",
            "What happens when Dorian stabs the painting at the end?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Basil Hallward's Studio",
                "summary": "Painter Basil Hallward completes a masterpiece portrait of radiant young Dorian Gray, fearing it reveals too much of his own devotion.",
                "content": (
                    "In a London studio heavy with the scent of roses and lilac, artist Basil Hallward unveils his finest full-length oil "
                    "painting—a portrait of extraordinarily handsome young Dorian Gray. Watching alongside him is Lord Henry Wotton, a witty "
                    "aristocrat armed with cynical epigrams.\n\n"
                    "Basil confesses he refuses to exhibit the canvas because he has put too much of his own soul and idolizing affection into "
                    "every brushstroke. Lord Henry mocks his scruples and insists on meeting the young sitter in person.\n\n"
                    "When Dorian steps out from behind the curtains—still innocent, impulsive, and unaware of his own beauty—Basil senses an "
                    "impending disaster as Lord Henry begins weaving golden words into the boy's ear."
                ),
            },
            {
                "number": 2,
                "title": "Lord Henry's Philosophy",
                "summary": "Lord Henry preaches hedonism and warns Dorian that youth will fade swiftly; terrified, Dorian wishes the painting would age instead of him.",
                "content": (
                    "As Dorian poses in the sunlit garden, Lord Henry delivers a dazzling sermon on New Hedonism: beauty and youth are the only "
                    "things worth having, and the sole way to get rid of a temptation is to yield to it. Time, he warns, is jealous and will "
                    "soon leave Dorian sallow, hollow-cheeked, and dull-eyed.\n\n"
                    "Minutes later, when Basil pronounces the portrait finished, Dorian gazes at his painted double with sudden anguish. "
                    "Realizing the canvas will remain forever young while he himself grows wrinkled and old, Dorian utters a reckless prayer: "
                    "'If it were I who was to be always young, and the picture that was to grow old! For that—I would give everything—I would "
                    "give my soul for that!'\n\n"
                    "Frightened by the bitterness in Dorian's voice, Basil reaches for a palette knife to destroy the painting, only for Dorian "
                    "to stop him and claim the portrait as his own."
                ),
            },
            {
                "number": 3,
                "title": "Sibyl Vane at the Theatre",
                "summary": "Dorian falls in love with poor Shakespearean actress Sibyl Vane, then cruelly abandons her when real love ruins her stage acting.",
                "content": (
                    "Weeks later, Dorian bursts into Lord Henry's home rapturously in love with Sibyl Vane, a seventeen-year-old actress "
                    "performing Juliet and Ophelia in a shabby East End theatre. Invited to watch her triumph, Basil and Lord Henry sit in a "
                    "box beside Dorian as the curtain rises.\n\n"
                    "To Dorian's humiliation, Sibyl delivers every line flatly and lifelessly. Backstage afterward, she joyfully confesses why: "
                    "before meeting him, she knew only the shadow world of art, whereas now true love has shown her what hollow imitations "
                    "her stage passions were.\n\n"
                    "Cold and humiliated, Dorian rejects her brutally—declaring he loved only her art and without it she is nothing. Returning "
                    "home near dawn, he stares in shock at Basil's portrait: a faint, unmistakable line of cruelty now curls around the painted "
                    "mouth."
                ),
            },
            {
                "number": 4,
                "title": "The Locked Attic Portrait",
                "summary": "After Sibyl takes her own life, Dorian locks the corrupting canvas in his childhood schoolroom and plunges into eighteen years of hidden excess.",
                "content": (
                    "Before Dorian can write a remorseful apology, Lord Henry brings news that Sibyl Vane has swallowed prussic acid in her "
                    "dressing room. Though shaken briefly, Lord Henry persuades Dorian to view her death purely as a tragic artistic episode.\n\n"
                    "Realizing the portrait truly bears every stain of his conscience while his own face remains untouched, Dorian hires "
                    "framers to haul the heavy canvas up to his dusty, unused childhood schoolroom and locks the door behind a velvet screen.\n\n"
                    "For eighteen years—seduced by a mysterious yellow-bound French novel sent by Lord Henry—Dorian pursues exotic sensations, "
                    "opium dens, and whispered scandals while keeping his boyish face unlined. Whenever he creeps upstairs to inspect the "
                    "attic, the painted figure grins back more bloated, blood-stained, and hideous than before."
                ),
            },
            {
                "number": 5,
                "title": "The Final Reckoning",
                "summary": "Dorian murders Basil Hallward in the attic; later, trying to destroy the cursed painting with a knife, he kills himself and restores the canvas.",
                "content": (
                    "On the eve of Dorian's thirty-eighth birthday, Basil Hallward visits to beg him to refute the rumors ruining his name. "
                    "Driven by sudden rage, Dorian leads Basil up to the locked schoolroom and tears away the screen. Horrified by the rotting "
                    "monster on his own canvas, Basil falls to his knees begging Dorian to pray—and in a blind frenzy, Dorian snatches a knife "
                    "and stabs his friend to death, blackmailing chemist Alan Campbell to dissolve the body.\n\n"
                    "Haunted afterward by paranoia and Sibyl's vengeful brother James Vane, Dorian resolves to reform—yet when he checks the "
                    "attic expecting improvement, only a new smirk of hypocrisy taints the painted eyes.\n\n"
                    "Desperate to erase the last witness of his crimes, Dorian seizes the murder knife and slashes the canvas. A piercing cry "
                    "echoes down to the servants. Breaking down the attic door, they find the magnificent portrait hanging intact in all its "
                    "youthful splendor—and sprawled on the floor beneath it, a withered, loathsome old man with a knife buried in his heart, "
                    "identifiable only by the rings upon his fingers."
                ),
            },
        ],
        "catalog": [
            ("DG01", 1, "Person", "Dorian Gray", "Radiant London youth who preserves eternal physical youth while his hidden portrait ages and rots.", "dorian gray youth soul portrait"),
            ("DG02", 1, "Person", "Basil Hallward", "Earnest painter whose idolizing portrait of Dorian becomes his own fatal undoing.", "basil hallward painter studio"),
            ("DG03", 2, "Person", "Lord Henry Wotton", "Witty aristocratic cynic whose New Hedonism corrupts Dorian's innocence.", "lord henry wotton hedonism epigrams"),
            ("DG04", 3, "Person", "Sibyl Vane", "Young actress whose genuine love for Dorian destroys her theatrical illusion and leads to tragedy.", "sibyl vane juliet actress"),
        ],
    },
    {
        "id": "book_transformers",
        "slug": "intro-to-transformers-modern-llms",
        "title": "Introduction to Transformers & Modern LLMs",
        "author": "The Fog Library Technical Press",
        "subtitle": "AI Engineering Handbook · Attention, Decoder Models & Local Inference",
        "genre": "Data Science & AI",
        "cover_accent": "#4c51bf",
        "description": (
            "A clear technical guide to subword tokenization, scaled dot-product self-attention, "
            "decoder-only causal Transformers like Llama 3 and Mistral, instruction tuning, and quantization."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Ch. 1–2", "name": "Tokens & Self-Attention", "unlock_chapter": 2, "note": "BPE subwords and Query-Key-Value contextual weighting."},
            {"rank": "Ch. 3–4", "name": "Causal Decoders & Alignment", "unlock_chapter": 4, "note": "Next-token prediction, RoPE, SFT, and preference tuning."},
            {"rank": "Ch. 5", "name": "Local Quantized Inference", "unlock_chapter": 5, "note": "KV caching and GGUF 4-bit weights powering Ollama."},
        ],
        "suggested_questions": [
            "How does scaled dot-product self-attention compute Query, Key, and Value weights?",
            "Why do modern chatbots like Llama 3 use decoder-only causal masking?",
            "How does quantization let large Transformers run locally via Ollama?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Tokenization and Subword Embeddings",
                "summary": "Transformers convert raw text into subword token IDs via Byte-Pair Encoding and map each token into a dense embedding vector.",
                "content": (
                    "Neural networks cannot read raw characters or English words directly; they operate on floating-point tensors. Before a "
                    "Transformer processes a prompt, a tokenizer splits text into discrete integer IDs drawn from a fixed vocabulary of roughly "
                    "32,000 to 128,000 subword units.\n\n"
                    "Algorithms like Byte-Pair Encoding (BPE) keep frequent words intact as single tokens while splitting rare words, code "
                    "identifiers, and multilingual scripts such as Khmer into smaller reusable pieces. This prevents out-of-vocabulary failures "
                    "while keeping sequence lengths compact.\n\n"
                    "An embedding lookup table then maps each integer ID into a dense vector (for example 4,096 dimensions in an 8B model), "
                    "paired with positional encoding—such as Rotary Position Embeddings (RoPE)—so the model knows word order."
                ),
            },
            {
                "number": 2,
                "title": "Self-Attention and Multi-Head Attention",
                "summary": "Every token projects Query, Key, and Value vectors so attention heads can dynamically route context across the entire prompt.",
                "content": (
                    "The breakthrough of the 2017 Transformer architecture ('Attention Is All You Need') replaced slow sequential recurrent "
                    "loops with parallel self-attention. Each token vector generates three learned projections: a Query (what I am looking for), "
                    "a Key (what information I hold), and a Value (what content I pass forward).\n\n"
                    "Scaled dot-product attention computes compatibility scores via (Q · K^T) / sqrt(d_k), applies softmax so weights sum "
                    "to 1, and takes the weighted sum of Values. Dividing by sqrt(d_k) keeps dot products from saturating softmax gradients.\n\n"
                    "Running multiple attention heads in parallel lets one head resolve pronoun references ('she' -> 'Irene Adler'), another "
                    "track syntactic dependencies, and another link citations like [C1] back to supporting claims."
                ),
            },
            {
                "number": 3,
                "title": "Decoder-Only Causal Transformers",
                "summary": "Chatbots like Llama 3 and Mistral stack masked self-attention and MLP blocks to predict the next token autoregressively.",
                "content": (
                    "While the original Transformer paired an encoder and decoder for translation, modern conversational LLMs—including GPT, "
                    "Llama 3, Mistral, and Gemini—are built primarily on decoder-only causal Transformer stacks. A triangular causal mask sets "
                    "attention scores for future tokens to negative infinity before softmax, ensuring token t attends only to tokens <= t.\n\n"
                    "Each Transformer layer pairs Multi-Head Attention (often using Grouped-Query Attention to shrink memory bandwidth) with a "
                    "position-wise feed-forward MLP (SwiGLU), stabilized by RMSNorm and residual skip connections.\n\n"
                    "At the final layer, a linear language-model head projects hidden states back onto vocabulary logits, and sampling controls "
                    "(temperature, top-p, top-k) select the next token autoregressively one step at a time."
                ),
            },
            {
                "number": 4,
                "title": "Pre-Training and Instruction Alignment",
                "summary": "Unsupervised next-token pre-training builds world knowledge, while SFT and preference tuning teach helpful dialogue and grounding.",
                "content": (
                    "A base Transformer trained purely on trillions of web and book tokens excels at text completion—if you ask a question, "
                    "it might simply invent three more questions. Turning a base model into a reliable assistant takes two post-training stages.\n\n"
                    "First, Supervised Fine-Tuning (SFT) trains the model on curated multi-turn chat transcripts formatted with explicit role "
                    "tokens (system, user, assistant). Next, alignment methods such as RLHF or Direct Preference Optimization (DPO) reward "
                    "truthful, concise, well-cited answers over hallucinations.\n\n"
                    "Even aligned Transformers still hallucinate facts beyond their cutoff or leak book spoilers—which is why pairing a "
                    "Transformer with a strict pre-filtered Hybrid RAG pipeline makes an AI library both conversational and verifiable."
                ),
            },
            {
                "number": 5,
                "title": "Local Inference, KV Cache, and Quantization",
                "summary": "KV caching avoids recomputing past attention keys, while 4-bit GGUF quantization fits 8B Transformers onto consumer hardware.",
                "content": (
                    "Generating a 300-token answer autoregressively would be painfully slow if the Transformer recomputed Keys and Values for "
                    "every prior token on each step. Instead, inference engines store past layer Keys and Values in a rolling KV Cache, so "
                    "each newly generated token only computes one fresh vector against cached history.\n\n"
                    "To fit billion-parameter weights into laptop RAM or consumer GPUs, weight quantization compresses 16-bit floats down to "
                    "4-bit integers (such as Q4_K_M in GGUF format used by llama.cpp and Ollama). This shrinks an 8-billion-parameter Llama 3 "
                    "model from ~16 GB down to ~4.7 GB with minimal accuracy loss.\n\n"
                    "Combined with streaming token output over Server-Sent Events (SSE), a local quantized Transformer can hold fluid, private "
                    "multi-turn conversations over your personal book library with zero cloud API cost."
                ),
            },
        ],
        "catalog": [
            ("TR01", 1, "Term", "Byte-Pair Encoding (BPE)", "Subword tokenization algorithm balancing vocabulary compactness with multilingual coverage.", "bpe tokenizer subword vocabulary"),
            ("TR02", 2, "Term", "Self-Attention (QKV)", "Scaled dot-product mechanism routing context across tokens via Query, Key, and Value matrices.", "self-attention query key value softmax"),
            ("TR03", 3, "Term", "Causal Mask", "Triangular attention mask preventing token t from peeking at future tokens > t.", "causal mask decoder autoregressive"),
            ("TR04", 5, "Term", "GGUF 4-bit Quantization", "Compressing 16-bit Transformer weights to ~4 bits so models like Llama 3 run locally in Ollama.", "quantization gguf ollama kv cache"),
        ],
    },
    {
        "id": "book_quant_finance",
        "slug": "quantitative-thinking-financial-markets",
        "title": "Quantitative Thinking & Financial Markets",
        "author": "The Fog Library Technical Press",
        "subtitle": "Course Handbook · Risk, Signals & Backtesting Discipline",
        "genre": "Finance & Economics",
        "cover_accent": "#1e6f5c",
        "description": (
            "Foundational principles of quantitative finance: compounding, volatility and Sharpe ratios, "
            "order-book liquidity, cross-sectional factor signals, and avoiding backtest overfitting."
        ),
        "default_bookmark": None,
        "has_pathway": True,
        "pathway": [
            {"rank": "Ch. 1–2", "name": "Compounding & Risk", "unlock_chapter": 2, "note": "Log returns, geometric drift, and volatility drag."},
            {"rank": "Ch. 3–4", "name": "Microstructure & Factors", "unlock_chapter": 4, "note": "Bid-ask spreads, market impact, and momentum/value factors."},
            {"rank": "Ch. 5", "name": "Backtest Integrity", "unlock_chapter": 5, "note": "Look-ahead bias, survivorship bias, and out-of-sample discipline."},
        ],
        "suggested_questions": [
            "Why is geometric return lower than arithmetic mean return when volatility is high?",
            "What causes backtest overfitting and look-ahead bias?",
            "How do bid-ask spreads and slippage affect quantitative strategies?",
        ],
        "chapters": [
            {
                "number": 1,
                "title": "Time Value and Compounding",
                "summary": "Asset returns compound multiplicatively, making log returns additive and revealing why large drawdowns hurt disproportionately.",
                "content": (
                    "Every valuation model in finance rests on the time value of money: a dollar received today can be invested to earn a "
                    "yield, making it worth more than an identical dollar promised years in the future. Discounting expected cash flows back "
                    "to present value forces discipline across bonds, equities, and project analysis.\n\n"
                    "Because portfolio wealth multiplies over time, arithmetic average returns deceive investors whenever volatility is present. "
                    "A +50% gain followed by a -50% loss averages 0% arithmetically, yet leaves the portfolio down 25% overall. Working with "
                    "continuously compounded log returns turns multiplicative wealth paths into clean additive sums.\n\n"
                    "Roughly speaking, compound geometric growth equals arithmetic expected return minus half the variance (sigma^2 / 2)—a "
                    "phenomenon known as volatility drag."
                ),
            },
            {
                "number": 2,
                "title": "Risk, Return, and Volatility",
                "summary": "The Sharpe ratio measures excess return per unit of risk, while diversification reduces idiosyncratic noise without sacrificing expected return.",
                "content": (
                    "Raw return without a risk denominator tells half a story. Two portfolios returning 12% annually behave completely "
                    "differently if one fluctuates gently at 6% annualized volatility while the other lurches 35% and faces margin calls.\n\n"
                    "Quantitative analysts evaluate risk-adjusted performance primarily via the Sharpe ratio—excess return over the risk-free "
                    "rate divided by portfolio standard deviation—alongside maximum drawdown and tail-loss metrics such as Conditional Value "
                    "at Risk (CVaR).\n\n"
                    "Combining imperfectly correlated return streams lowers portfolio variance faster than it lowers return, illustrating "
                    "Harry Markowitz's insight that diversification is the closest thing to a free lunch in financial markets."
                ),
            },
            {
                "number": 3,
                "title": "Market Microstructure and Liquidity",
                "summary": "Real execution pays bid-ask spreads, fees, and market impact; strategies that ignore liquidity fail outside paper simulations.",
                "content": (
                    "Textbook models often assume traders buy and sell unlimited shares instantaneously at a single mid-price. Real exchanges "
                    "operate limit order books where patient liquidity providers post resting bids and asks while impatient market orders cross "
                    "the bid-ask spread.\n\n"
                    "For high-turnover signals, transaction costs—spread, exchange fees, borrow rates for shorting, and price impact when large "
                    "orders consume shallow book depth—routinely exceed gross theoretical alpha.\n\n"
                    "Estimating slippage conservatively as a nonlinear function of order size relative to daily volume prevents paper winners "
                    "from collapsing in live execution."
                ),
            },
            {
                "number": 4,
                "title": "Factor Models and Signal Research",
                "summary": "Cross-sectional factors such as value, momentum, quality, and low volatility decompose returns into systematic premia and pure alpha.",
                "content": (
                    "Rather than forecasting every stock in isolation, factor models explain returns using common exposures: overall market "
                    "beta, firm size, valuation ratios (value), trailing 12-month performance (momentum), profitability (quality), and volatility.\n\n"
                    "Decomposing a strategy against known factors reveals whether an apparent edge is genuine idiosyncratic alpha or merely "
                    "disguised leverage on market beta or crowded momentum.\n\n"
                    "Clean signal construction normalizes scores cross-sectionally (rank or z-score per date), neutralizes sector tilts, and "
                    "monitors Information Coefficient (IC)—the rank correlation between today's signal and next period's realized returns."
                ),
            },
            {
                "number": 5,
                "title": "Backtesting Pitfalls and Overfitting",
                "summary": "Look-ahead bias, survivorship bias, and multiple-hypothesis testing turn historical noise into illusory backtest profits.",
                "content": (
                    "The easiest person to fool with a historical simulation is the researcher running it. Look-ahead bias creeps in whenever "
                    "a model accidentally uses future prices, restated financial statements released months later, or full-sample standardization "
                    "parameters.\n\n"
                    "Survivorship bias omits delisted and bankrupt companies from historical universes, artificially inflating buy-and-hold "
                    "performance. Meanwhile, testing hundreds of parameter tweaks on the same dataset guarantees finding spurious patterns "
                    "that evaporate immediately out of sample.\n\n"
                    "Disciplined quantitative research enforces strict point-in-time data, walk-forward validation, transaction-cost stress "
                    "tests, and economic intuition before trusting any model with capital."
                ),
            },
        ],
        "catalog": [
            ("Q01", 1, "Term", "Volatility Drag", "Reduction in compound geometric growth approximately equal to half of return variance.", "volatility drag geometric log return"),
            ("Q02", 2, "Term", "Sharpe Ratio", "Excess return over the risk-free rate divided by annualized return volatility.", "sharpe ratio risk adjusted cvar"),
            ("Q03", 3, "Term", "Market Impact", "Adverse price movement caused by consuming order-book liquidity during execution.", "bid ask spread slippage market impact"),
            ("Q04", 5, "Term", "Look-Ahead Bias", "Backtest error from leaking future information not actually available at decision time.", "look ahead survivorship overfitting backtest"),
        ],
    },
]
