<img src="assets/studia.svg" width="56" alt="">

# LectureScribe

LectureScribe to rejestrator wykładów dla Windows. Nagrywa dźwięk systemowy i wybrane okno, transkrybuje mowę lokalnie za pomocą Whispera i zapisuje dokument Word z kadrami wykładu. Aplikacja i jej skrót w systemie Windows noszą nazwę **Studia**.

## Instalacja

Na Windows x64 z Pythonem i pip otwórz PowerShell w katalogu projektu i uruchom `./Instaluj.ps1`. Pierwsza instalacja pobiera kilka GB danych, w tym model rozpoznawania mowy. Po instalacji aplikacja działa lokalnie.

Uruchom skrót **Studia** na pulpicie lub dwukrotnie kliknij `Studia.cmd`. Domyślnie interfejs jest angielski, a język wykładu polski. W górnym pasku **PL** przełącza interfejs na polski, **EN** na angielski. Program pamięta język i motyw. Poniższe instrukcje pierwszego nagrania podają nazwy przycisków po przełączeniu na polski.

## Kontynuacja wykładu

Po kliknięciu **Stop recording** obok **New recording** pojawia się **Resume lecture**. Jedno kliknięcie wznawia ten sam wykład bez wybierania folderu. Jeśli trwa jeszcze zapis, wznowienie nastąpi po jego zakończeniu. Do tego czasu możesz kliknąć **Cancel resume**. Dźwięk z przerwy nie trafia do nagrania. Po wybraniu okna aplikacji program ponownie łączy się z nim przed rozpoczęciem zapisu. **New recording** tworzy oddzielny wykład.

Żeby wrócić do wcześniejszego wykładu lub kontynuować po ponownym uruchomieniu programu, skorzystaj z przycisku w górnym pasku.

1. Zakończ pierwszą część przez **Stop recording** i poczekaj na **Lecture saved**. Jeżeli nadal działa starsza wersja aplikacji, zamknij ją po zapisaniu i uruchom ponownie ze skrótu.
2. Kliknij **Continue lecture** i wskaż folder wykładu z plikiem `Transcript.txt`. Aplikacja wczyta tekst, czas, kadry i znaczniki. Możesz też wybrać starszy wykład z plikiem `Transkrypcja.txt`. Samo otwarcie folderu nic w nim nie zmienia.
3. Wybierz ponownie źródło dźwięku i okno aplikacji. Sprawdź podgląd i kliknij **Resume recording**. **Resume** obok miniatury dotyczy tylko podglądu obrazu.
4. Zamknij poprzedni dokument Word i odtwarzacz nagrania przed połączeniem plików. Kliknij **Stop recording** i poczekaj na zakończenie zapisu.

Nowy fragment zaczyna się w chwili zakończenia poprzedniego, bez czasu przerwy. Transkrypcja, znaczniki i dokument Word pokazują w tym miejscu `-after reset #1-`, a przy kolejnym wznowieniu `-after reset #2-` itd. Aplikacja łączy dźwięk i film. Części bez obrazu mają w filmie czarne tło. Kadry zachowują ciągłą numerację w `Slides`.

Podczas łączenia potrzebne jest wolne miejsce na pliki tymczasowe. Po udanym zapisie aplikacja usuwa je. Jeśli nie da się połączyć filmu, znajdziesz go np. w `Video/Lecture #2.mp4`. Jeśli nie uda się zapisać całego wykładu, aplikacja zachowa nowe pliki z numerami w `Working`, `Video` i `Slides`. Przy pierwszej kontynuacji wykładu ze starszej wersji aplikacja zachowa wcześniejsze dokumenty i zawartość dawnych folderów `Czesci` lub `Working/Parts` w archiwum ZIP w `Working`.

## Teams i automatyczne wyjście

Wybierz okno trwającego spotkania w aplikacji Teams dla Windows w **App window**. Zaznacz **Teams • Auto-leave** i wybierz minimalny czas ciszy — 20 sekund albo 1, 2, 3, 5 lub 10 minut. Domyślnie są to dwie minuty. Opcja jest wyłączona przy każdym nowym nagraniu. Działa tylko dla konkretnego wybranego okna aplikacji Teams.

Program szuka w rozpoznanej mowie wyraźnego zakończenia, np. „kończymy dzisiejszy wykład” albo „dziękuję bardzo, do widzenia”. Sama cisza, pytanie o zakończenie lub zapowiedź przerwy nie powinny uruchamiać wyjścia. Kolejne wypowiedzi mogą anulować odliczanie. Dźwięki z innych aplikacji mogą opóźniać wyjście. Odznacz opcję, aby anulować. Po odliczaniu program szuka przycisku **Leave** w wybranym oknie, a po wykryciu wyjścia zatrzymuje nagranie i zapisuje wykład. W razie braku potwierdzenia kontynuuje nagrywanie i pokazuje ostrzeżenie.

Rozpoznawanie opiera się na tekście i aktywności dźwięku. Nie identyfikuje prowadzącego, więc wypowiedź studenta także może zostać uznana za zakończenie. W razie wątpliwości wyłącz tę opcję. Aplikacja nie używa polecenia zakończenia spotkania dla wszystkich.

## Transkrypcja zdaniowa

Tekst powstaje na bieżąco. Ostatni fragment jest widoczny jako wersja robocza, a kolejne słowa są dołączane do tego samego zdania. Program uwzględnia interpunkcję, częste skróty, pauzy i wielokropki. W TXT każde zdanie zaczyna się od czasu. Granice zdań są przybliżone. W starszych nagraniach kilka zdań z pojedynczego fragmentu może mieć ten sam czas.

## Pierwsze nagranie

1. Wpisz przedmiot, np. **Fizyka**. Przy **Folder przedmiotu** kliknij **Wybierz…** lub wklej pełną ścieżkę z Eksploratora i kliknij **Zapamiętaj folder**. Możesz wskazać lokalny folder OneDrive albo Google Drive. Wpisz nazwę podfolderu, np. **Wykład 04 – Dynamika**. Przed nagraniem sprawdź ścieżkę widoczną poniżej pola. Po najechaniu myszą zobaczysz ją w całości.
2. Wybierz wyjście audio, na którym słyszysz prowadzącego. Przy podłączeniu słuchawek kliknij **Odśwież**. Dźwięk musi trafiać na to wyjście przez cały wykład. Program zapisuje wszystkie odgłosy z tego wyjścia, w tym powiadomienia. Mikrofon jest wyłączony.
3. Wybierz język. Dla wykładu po polsku najlepiej zostawić **Polski**.
4. W **Okno aplikacji** wybierz okno, w którym jest wykład. Lista odświeża się po rozwinięciu. Sprawdź podgląd na żywo, w razie potrzeby kliknij **Powiększ**. Wybierz film z kadrami albo same slajdy. Przed rozpoczęciem nagrania podgląd nie zapisuje obrazu na dysku.
5. Kliknij **Rozpocznij nagrywanie**. Sprawdź pasek sygnału dźwięku. Po kilku sekundach mowy powinien się pojawić pierwszy tekst. Przycisk **Oznacz moment** zapamiętuje czas kliknięcia i opcjonalną uwagę.
6. Kliknij **Zakończ nagrywanie**. Poczekaj na komunikat **Zapisano wykład**. Przycisk **Folder wykładu** otwiera folder właśnie zakończonych zajęć.

Nagrywaj za zgodą uczestników i zgodnie z zasadami zajęć. Program nie przesyła plików do sieci. Jeśli wskażesz synchronizowany folder, jego zawartość może być wysyłana w chmurę przez usługę synchronizacji.

## Foldery przedmiotów

Program zapamiętuje folder osobno dla każdego przedmiotu. Wybierz przedmiot z listy, by przywrócić ścieżkę. Możesz też wybrać folder jako pierwszy, a program zaproponuje jego nazwę jako przedmiot. Ścieżki z Eksploratora i adresy `file:///` są obsługiwane. W przypadku dysku w chmurze użyj lokalnej ścieżki do zsynchronizowanego folderu. Przycisk **Folder przedmiotu** otwiera tę lokalizację. Aby wrócić do domyślnego zapisu, wyczyść ścieżkę i kliknij **Zapamiętaj folder**.

Przykładowo wybór folderu `D:\Studia\Fizyka` i nazwy `Wykład 04 – Dynamika` zapisze materiały bezpośrednio w `D:\Studia\Fizyka\Wykład 04 – Dynamika`. Bez nazwy podfolderu aplikacja użyje daty i godziny. Jeśli podfolder już istnieje, otrzymasz nowy z dopiskiem (1), (2) itd. Gdy przypisany dysk będzie niedostępny, program zgłosi problem przed startem.

## Wybór obrazu

| Tryb | Co zostanie zapisane |
| --- | --- |
| Bez obrazu | Dźwięk i tekst. |
| Tylko slajdy i dźwięk | Dźwięk, tekst i obrazy po wykryciu stabilnej zmiany. Krótkie lub niewielkie zmiany mogą zostać pominięte. |
| Film z dźwiękiem i kadry | Film MP4 i wybrane kadry oprócz dźwięku i tekstu. Użyj, gdy na zajęciach pojawiają się aplikacje, obliczenia, rysowanie lub demonstracje bez komentarza. |

Aplikacja przechwytuje obraz **jednego okna** przez Windows Graphics Capture. Możesz je przesunąć lub zasłonić. Nie minimalizuj go i nie blokuj komputera. Jeśli wykład odbywa się w przeglądarce, najlepiej umieścić go w osobnym oknie. Zmiana karty w nagrywanym oknie będzie widoczna na nagraniu. Osobne okna, np. udostępniony ekran otwarty w nowym oknie Teams, trzeba wybrać przed startem. Treści chronione mogą być niewidoczne. Zamknięcie wybranego okna kończy zapis obrazu, a dźwięk i transkrypcja działają dalej. Po zatrzymaniu nagrania podgląd jest zamykany. Kliknij **Wznów**, aby ponownie sprawdzić obraz.

Film ma maksymalnie 1920 × 1080 pikseli i około 8 klatek na sekundę. Program zachowuje demonstracje do późniejszego opracowania. Przy dłuższym pokazie zostaw kilka GB wolnego miejsca, również na czas łączenia plików.

## Postęp i wyniki

Procent pokazuje, ile dotychczas nagranego dźwięku model już przetworzył, łącznie z ciszą. Podczas nagrywania może spadać, ponieważ przybywa audio. Opóźnienie to czas pozostający do rozpoznania. Tekst aktualizuje się zwykle co 6–10 sekund plus czas obliczeń. Model Whisper large-v3-turbo działa lokalnie przez faster-whisper, w pierwszej kolejności na GPU. Tryb CPU jest wolniejszy. Sprawdź szczególnie wzory, nazwiska i liczby.

Aplikacja zapisuje wykład w wybranym folderze przedmiotu. Domyślna biblioteka to `Lectures`. Wcześniejsze przedmioty z `Wyklady` pozostają dostępne na liście.

- `Transcript.txt` jest jedynym plikiem zapisywanym bezpośrednio w folderze wykładu. Zawiera transkrypcję ze znacznikami czasu.
- `Video/Lecture.mp4` zawiera film z dźwiękiem. Folder `Video` powstaje tylko przy zapisie filmu.
- `Slides` zawiera kolejne kadry wykładu, jeżeli zostały zapisane.
- `Working` zawiera nagranie `Recording.wav`, dokument Word z kadrami `Lecture.docx`, metadane `Lecture.json` i polecenie `Notes.md`. Zależnie od trybu pojawią się też znaczniki `Markers.txt`.

Zachowaj folder `Working`, żeby móc wznowić wykład. Aby uzyskać opracowane notatki, kliknij **Kopiuj polecenie do notatek** i wklej je do rozmowy w T3 Code na tym komputerze. Dopiero wtedy zlecasz dodatkową analizę materiałów. Możesz wcześniej przejrzeć polecenie w pliku `Working/Notes.md`.

**Wczytaj nagranie** pozwala przetworzyć istniejący plik lub ponowić transkrypcję z WAV po błędzie. Przy imporcie wideo program analizuje wyłącznie dźwięk. Wynik trafia do nowego folderu. Jeżeli wystąpią problemy, sprawdź komunikat w oknie i plik `Studia.log`.

## Ponowna instalacja i testy

Skrypt `./Instaluj.ps1` pobiera lokalne środowisko Python 3.12, zależności, biblioteki NVIDIA i [model Whisper](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo). Model jest sprawdzany za pomocą sum SHA-256. Foldery środowiska, modelu i prywatnych wykładów są pomijane przez Git.

Uruchom testy poleceniem `./.venv/Scripts/python.exe -m unittest -v`. Pełna próba wykorzystuje zmienną środowiskową `STUDIA_SAMPLE` ze ścieżką do lokalnego syntetycznego nagrania testowego `.tools/demo.wav` (mono, PCM 16-bit, 16 kHz, około 15 s). Testy symulują obraz i wejście audio. Ustaw `$env:STUDIA_WINDOW_TEST="1"`, aby dodatkowo sprawdzić natywne przechwytywanie dwóch nakładających się okien testowych na interaktywnym pulpicie.
