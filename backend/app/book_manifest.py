"""Full-text public-domain books imported from Project Gutenberg.

Each entry: (gutenberg_id, existing_book_id_or_None, genre, short description, starter question).
Entries with an existing id replace that seed book's summary chapters with the full text.
"""

CAMBODIA = "Cambodia & Southeast Asia"

BOOKS = [
    # --- existing seed classics: replace summaries with the complete text ---
    (84, "book_frankenstein", "Gothic & Horror", "Victor Frankenstein builds a living being and flees from what he has made.", "Why does Victor Frankenstein abandon his creature?"),
    (132, "book_art_of_war", "Strategy & Philosophy", "Sun Tzu's classic on strategy, with Lionel Giles' translation and commentary.", "What does Sun Tzu say about winning without fighting?"),
    (1661, "book_sherlock", "Mystery", "Twelve Sherlock Holmes cases, from A Scandal in Bohemia to The Copper Beeches.", "How does Holmes solve the Red-Headed League?"),
    (2680, "book_meditations", "Philosophy", "The private notebooks of the Stoic emperor Marcus Aurelius.", "What does Marcus Aurelius say about anger?"),
    (1232, "book_prince", "Politics", "Machiavelli's handbook on gaining and keeping power.", "Is it better for a prince to be loved or feared?"),
    (1342, "book_pride", "Classic Fiction", "Elizabeth Bennet, Mr. Darcy, and the trouble with first impressions.", "Why does Elizabeth reject Darcy's first proposal?"),
    (35, "book_time_machine", "Science Fiction", "A Victorian inventor travels to the year 802,701 and meets the Eloi and Morlocks.", "Who are the Morlocks in The Time Machine?"),
    (174, "book_dorian", "Gothic & Horror", "A portrait ages while its beautiful owner does not.", "What happens to Dorian Gray's portrait?"),
    # --- Cambodia (5) ---
    (46559, None, CAMBODIA, "Henri Mouhot's 1858-60 journals through Siam and Cambodia, the travels that made Angkor famous in Europe. Vol. 1.", "What did Henri Mouhot see in Cambodia?"),
    (46560, None, CAMBODIA, "Mouhot's journals, Vol. 2: Angkor Thom, remarks on Cambodia and its ruins, Laos, and a Cambodian vocabulary.", "How does Mouhot describe Angkor Thom?"),
    (78626, None, CAMBODIA, "Harry A. Franck's 1920s travels through French Indo-China, with long chapters on Cambodia, Phnom Penh and Angkor.", "What does Harry Franck say about the Cambodians at home?"),
    (70536, None, CAMBODIA, "Edgar Rice Burroughs' jungle adventure set among lost Khmer cities in the Cambodian jungle.", "Who is Fou-tan in The Land of Hidden Men?"),
    (74490, None, CAMBODIA, "Nelson S. Bond's wartime adventure novel set in the ruins of Angkor, Cambodia.", "What is the mystery of Angkor in Gods of the Jungle?"),
    # --- Classic fiction & adventure ---
    (11, None, "Children's Classics", "Alice follows the White Rabbit into Wonderland.", "What happens at the Mad Tea-Party?"),
    (345, None, "Gothic & Horror", "Jonathan Harker, Mina, Van Helsing and the Count, told in letters and diaries.", "How does Jonathan Harker escape Castle Dracula?"),
    (1260, None, "Classic Fiction", "An orphaned governess, Thornfield Hall, and Mr. Rochester's secret.", "What is Mr. Rochester's secret?"),
    (64317, None, "Classic Fiction", "Jay Gatsby's parties and his longing for Daisy Buchanan, narrated by Nick Carraway.", "Why does Gatsby throw his parties?"),
    (98, None, "Classic Fiction", "London and Paris before and during the French Revolution.", "Who is Sydney Carton?"),
    (120, None, "Adventure", "Jim Hawkins, Long John Silver and a treasure map.", "How does Jim find out Long John Silver is a pirate?"),
    (43, None, "Gothic & Horror", "A respected doctor and his monstrous other self.", "What is the link between Dr. Jekyll and Mr. Hyde?"),
    (36, None, "Science Fiction", "Martians invade England with heat-rays and tripods.", "How are the Martians finally defeated?"),
    (103, None, "Adventure", "Phileas Fogg bets he can circle the globe in eighty days.", "Why does Phileas Fogg travel around the world?"),
    (164, None, "Science Fiction", "Captain Nemo and the submarine Nautilus.", "Who is Captain Nemo?"),
    (768, None, "Classic Fiction", "Heathcliff and Catherine on the Yorkshire moors.", "Why does Heathcliff seek revenge?"),
    (161, None, "Classic Fiction", "Elinor and Marianne Dashwood weigh sense against feeling.", "How are Elinor and Marianne different?"),
    (2852, None, "Mystery", "Holmes and Watson investigate a spectral hound on Dartmoor.", "What is the legend of the Baskerville hound?"),
    (244, None, "Mystery", "The first Sherlock Holmes novel: Holmes meets Watson.", "How do Holmes and Watson first meet?"),
    (215, None, "Adventure", "Buck, a stolen dog, learns to survive in the Klondike.", "How does Buck change in the Yukon?"),
    (74, None, "Adventure", "Tom Sawyer's adventures on the Mississippi.", "How does Tom get the fence whitewashed?"),
    (236, None, "Children's Classics", "Mowgli, Baloo, Bagheera and Shere Khan.", "Who raises Mowgli in the jungle?"),
    (16, None, "Children's Classics", "Peter Pan takes Wendy and her brothers to Neverland.", "Who is Captain Hook?"),
    (55, None, "Children's Classics", "Dorothy, the Scarecrow, the Tin Woodman and the Lion travel to Oz.", "What does the Scarecrow want from the Wizard?"),
    (1400, None, "Classic Fiction", "Pip, Miss Havisham, Estella and a mysterious benefactor.", "Who is Pip's secret benefactor?"),
    (5200, None, "Classic Fiction", "Gregor Samsa wakes up transformed into an insect.", "How does Gregor's family react to his transformation?"),
    (219, None, "Classic Fiction", "Marlow's journey up the Congo River in search of Kurtz.", "Who is Kurtz in Heart of Darkness?"),
    (1727, None, "Epic & Poetry", "Odysseus' ten-year voyage home to Ithaca (Butler translation).", "How does Odysseus escape the Cyclops?"),
    (25344, None, "Classic Fiction", "Hester Prynne and the scarlet letter A in Puritan Boston.", "What does the scarlet letter mean?"),
    (45, None, "Children's Classics", "Anne Shirley, an imaginative orphan, comes to Green Gables.", "How does Anne come to live at Green Gables?"),
    (113, None, "Children's Classics", "Mary Lennox discovers a hidden, locked garden.", "How does Mary find the secret garden?"),
    (521, None, "Adventure", "A castaway survives years alone on an island.", "How does Robinson Crusoe survive on the island?"),
    (829, None, "Adventure", "Gulliver's voyages to Lilliput, Brobdingnag, Laputa and the land of the Houyhnhnms.", "What happens to Gulliver in Lilliput?"),
    (863, None, "Mystery", "Hercule Poirot's first case: a poisoning at Styles Court.", "Who poisoned Mrs. Inglethorp?"),
    (558, None, "Mystery", "Richard Hannay is hunted across Scotland by spies.", "What are the thirty-nine steps?"),
    # --- Philosophy & politics ---
    (1497, None, "Philosophy", "Plato's dialogue on justice and the ideal city (Jowett translation).", "What is the allegory of the cave?"),
    (4363, None, "Philosophy", "Nietzsche's attack on the prejudices of philosophers.", "What does Nietzsche mean by master and slave morality?"),
    (2130, None, "Politics", "Thomas More's imagined island republic.", "How is property organised in Utopia?"),
    (59, None, "Philosophy", "Descartes' method of doubt: 'I think, therefore I am'.", "What are Descartes' four rules of method?"),
    (5827, None, "Philosophy", "Bertrand Russell's short introduction to the big questions of knowledge.", "How does Russell distinguish appearance from reality?"),
    (147, None, "Politics", "Thomas Paine's 1776 pamphlet arguing for American independence.", "Why does Paine argue against hereditary monarchy?"),
    # --- Science & mathematics ---
    (1228, None, "Science", "Darwin's theory of evolution by natural selection (1st edition).", "What does Darwin mean by natural selection?"),
    (30155, None, "Science", "Einstein explains special and general relativity for the general reader.", "What is the relativity of simultaneity?"),
    (201, None, "Mathematics", "A square in a two-dimensional world discovers the third dimension.", "How does A Square discover the third dimension?"),
    (58881, None, "Mathematics", "Laplace's classic introduction to probability theory.", "How does Laplace define probability?"),
    # --- Economics ---
    (3300, None, "Economics", "Adam Smith on the division of labour, markets and the wealth of nations.", "What does Adam Smith say about the division of labour?"),
    (833, None, "Economics", "Veblen's theory of conspicuous consumption and leisure.", "What is conspicuous consumption?"),
    # --- History & memoir ---
    (20203, None, "History & Memoir", "Benjamin Franklin's own account of his life.", "What were Franklin's thirteen virtues?"),
    (23, None, "History & Memoir", "Frederick Douglass' first-hand account of slavery and escape.", "How did Frederick Douglass learn to read?"),
    (408, None, "History & Memoir", "W. E. B. Du Bois' essays on race in America after emancipation.", "What does Du Bois mean by double consciousness?"),
]
