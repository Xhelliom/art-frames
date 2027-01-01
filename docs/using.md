# Using Art Frames

This page explains the main pages of the Art Frames web app. To install Art Frames, see the [README](../README.md#install).

## The sidebar

- **Home:** what each TV shows now.
- The TV selector names the TV that the next pages act on:
  - **Now:** what the TV shows, and why.
  - **Schedule:** which layout or artwork shows when, and the turn-on time.
  - **Display settings:** the look, mats, brightness and screen tests.
  - **Sensor:** the optional room sensor.
  - **Health:** problems to fix on this TV.
  - **TV settings:** the name, the address and pairing.
- **Content** and **Settings** apply to every TV. Under **Content**:
  - **Artwork:** your artwork (it opens first), **Explore**, **Find art** and **Playlists**. The continuous artwork is chosen in each TV’s **Schedule**.
  - **Layouts:** see the installed layouts and change their settings.
- Under **Settings**:
  - **Household settings:** the timezone, the refresh speed, and the artwork rhythm and filters.
  - **Server:** how you reach Art Frames, your password, device tokens, updates and backups.

## Who decides what the TV shows

Three levels, from the strongest to the weakest. The TV's **Now** page says which one applies.

1. **What you choose by hand.** **Show now** puts an artwork, a playlist or a layout on one TV until the next change of the schedule (or 4 hours), for 1 hour, or until you resume. **Back to automatic** ends it. The banner then starts with **Chosen by hand**, and otherwise with **Automatic**. **More like this** is a choice by hand too: see [Discovery and “More like this”](#discovery-and-more-like-this).
2. **At set times.** Each TV has its own schedule: during a moment, the TV shows that layout or that playlist, and two layouts at the same time take turns. The banner says **on the schedule**.
3. **Continuous artwork.** The rest of the day, the TV shows an artwork picked from what is switched on in **Schedule**, under **Continuous artwork**: **My selection**, **Discovery** and your playlists. The banner says **Continuous artwork**, then **My selection**, **Discovery** or **playlist** *name*.

Within the third level:

- What is switched on takes turns, one source at each change of artwork. A new playlist is switched on.
- A playlist with dates can play only during them, or all year. During its dates it plays alone, and the banner says until when (**playlist Noël, alone until January 6**). Two overlapping periods take turns. A playlist you switch off does not play, even during its dates.
- **Ready-made playlists**, on the Playlists page, add Christmas, the four seasons, seascapes, flowers, snowy landscapes, night and Japanese prints in one click: each comes with its dates when it is a season, works chosen by hand, a theme of Explore whose works come in at once and keep coming, and searches that bring more. The theme brings nothing until Explore has gathered works. Change or delete it like any other. From November 15 to January 6, Christmas is put forward until you have it. `scripts/check_ready_playlists.py` asks the museums about every chosen work again.
- A switch takes effect at the next change of artwork. The start of a playlist's period does not wait.
- **This TV plays something else** gives one TV its own choice instead of the household's. It wins over dates and switches, and applies at once. The banner says **This TV’s setting**.
- **Discovery**, off until you switch it on, brings a new work at each of its turns, close to those of **My selection**: the same subject, period or artist. It waits in **Discoveries** with its reason: **Keep** it, or it goes after 30 days. The TV’s page names it under the picture, with its reason: **Keep** files it in My selection, and **Undo** takes that back; **Never show again** deletes it for good and puts another work of the same source on every TV that shows it. A TV that is off or shows a programme is left alone, and changes when it is back in Art Mode. While My selection is empty, Discovery brings museum masterpieces. It takes its works from what **Explore** has gathered, with your museums and content filters.
- While a source has nothing ready, **My selection** shows. For Discovery, the Schedule and the TV's page say why: Explore has gathered nothing yet, nothing new is close to your works, or a museum did not answer.
- **Paused**, on each artwork, takes that one work out without deleting it: no playlist picks it either. It stays in its playlists and collections.

None of this wakes a TV. A TV that is off, or that the room sensor turned off or blanked, shows nothing of it.

### Discovery and “More like this”

Two ways to find new works from one you like. In French they are « Découverte » and « Plus comme celle-ci », and **Keep** is « Garder ».

| | Discovery (« Découverte ») | More like this (« Plus comme celle-ci ») |
| --- | --- | --- |
| Starts from | All the works you kept | One work, and the labels you leave on |
| Where | A switch in **Schedule**, under **Continuous artwork** | A button on a work: under the picture on **Now**, in **Your artwork** and in **Explore** |
| Plays | At its turns, on every TV | At once, on one TV, for a while |
| A new work | At the household’s rhythm | Every 15 minutes or every hour |

**More like this** opens a form:

1. **In the same spirit**: the artist, the subjects, the themes and the period of the work. Tap a label to take it off or put it back; at least one must stay. The period starts off, because it says little by itself.
2. **A new work**: **Every 15 min** or **Every hour**. The household’s rhythm does not change.
3. **Until**: **In 2 hours**, **Midnight** or **I stop it**.
4. **On which TV**, with two TVs or more. Then **Start on** *name*.

Art Frames looks for a first work, then shows it. The TV must be on. While this radio plays, the TV’s **Now** page says **More like “Roses”**, until when, and what comes back after. Under the picture:

- **Keep** (« Garder ») files the work in **My selection**, and the radio goes on. **Undo** takes it back.
- **Never show again** (« Ne plus montrer ») deletes it for good and goes on to another.
- **Next** (« Suivante ») shows another work now. If a museum does not answer, the picture stays.
- **Stop** (« Arrêter ») goes back to automatic within about 30 seconds.
- **Turn it into a playlist** (« En faire une playlist ») makes a playlist with the works you kept, switched on, that goes on filling with the same labels. The radio goes on too. If you keep more works after that, **Add the works kept since** puts them in.

**Schedule** says **Radio playing** in its banner. When nothing close is left, Art Frames widens its search, then stops, goes back to automatic and says so on **Now**. A work that you do not keep stays 30 days in **Discoveries**.

Both take their works from what **Explore** has gathered, with your museums and content filters, wider than high and in 4K. Neither shows again a work you already had or refused, and neither turns a TV on. When too little is known about a work, the form says so and offers nothing to start.

### The Schedule page

At the top, **Now, automatic** names what the TV shows, until when and what follows. During a choice by hand, a banner says that instead. Below it, from top to bottom:

- **Continuous artwork:** **My selection**, **Discovery** and every playlist, each with a switch. The line under a name says where its works come from: **Only the works you kept** (My selection), **New works, close to those you keep** (Discovery), **Fills by itself** (a playlist with keywords, a saved search, a museum or a theme) or **Works chosen by hand**. Dates and waiting states show beside it. **New artwork** says how often it changes and opens that setting.
- **At set times:** tabs for every day or one weekday, a strip of the day where your moments lie on the continuous artwork, and the list of moments. **Add a moment** asks for **Artwork** (My selection, Discovery or one playlist) or **Layouts** (one installed layout), then **From** and **To**. A sentence sums up what the TV will show and what comes back after. Select a moment to change or remove it; you can also drag its block on the strip.
- **Turn on the TV** and **Start from a template**.

A playlist in a moment plays in its hours whatever its dates, its switch and this TV's own setting. A playlist with no work yet is marked **(empty)**, and **My selection** shows meanwhile. Two moments with artwork cannot share a time; artwork and a layout take turns. The strip needs no layout. With a custom page, only a moment with My selection or a playlist changes what the TV shows.

## Layouts

Each layout has its own page with the fields that the layout declares. After you save a secret field, Art Frames shows it as **Saved** and never shows the value again. Use **Replace** to change it, or **Remove** to clear it.

## Artwork

- **Your artwork** lists your pieces as a grid of pictures, two across on a phone. Tap a picture to open its page: **Show on TV**, **More like this**, **Paused**, playlists, collections, framing, source and **Delete** are there, and **Back** returns to the grid where you left it. **+**, next to **My selection**, holds **Upload artwork** and **Import images**.
- **Your artwork** has two tabs. **My selection** holds the pieces you added. **Discoveries** holds the pieces that Art Frames finds on its own. On a discovery’s page, **Keep** moves it to **My selection**, and **Never show again** deletes it and remembers not to take it again. Art Frames deletes a discovery 30 days after a TV showed it, unless you keep it or a playlist holds it.
- To act on several pieces of **My selection**, press **Choose**, or hold a finger on a picture. Then each tap chooses a piece or lets it go, **Choose all** takes every piece shown, and the bar at the bottom offers **Playlist**, **File**, **Pause** and **Delete**. **Pause** becomes **Resume** when every chosen piece is paused (without JavaScript, both can show). **Playlist** and **File** open a list of those you have, then **New playlist…** or **New collection…**. The pieces stay chosen after each, so you can go on. The cross, or the phone’s **Back**, leaves.
- A **paused** piece is never picked to show by itself, neither from **My selection** nor from a playlist. It is greyed in the grid, and the **Paused** chip shows them all while there is one. It keeps its playlists and collections, so **Resume** puts everything back. **Show on TV** and **More like this** work as before.
- **Collections** file the pieces of **My selection**. The chips at the top show all of them, one collection, or those with **No collection**; **+ New** makes a collection. To file pieces, choose them, then press **File**. A piece can be in several collections. Open a collection to rename or delete it. To take a piece out, open its page, then **Collections** and **Remove from**; the same place files it in another one. None of these deletes a piece: it stays in **Your artwork**. You can also choose the collection as you add: **File in**, next to the button that adds, is in **Import images** (under **+**), and in the sheet of a work in **Explore** and **Find art**, under **File in a collection**. Choose one, or **New collection…** and its name. The choice then holds for every work you add from that page, also with the button of a card, until you choose **No collection**. A collection does not play by itself: open it and press **Make it a playlist** to get a playlist of the same name, switched on, that follows it.
- **Delete**, at the foot of the page of a piece of **My selection**, removes it and erases its image file for good. To delete several, choose them as below, then press **Delete**. Art Frames asks first and names the playlists and collections they leave. A deleted piece is not found again by a saved search or a playlist; you can still add it back yourself.
- **Explore** browses works that Art Frames gathers from the museums at night: **By museum**, **By category** or by **Themes**, ready-made groups such as The Impressionists. Inside one, choose a **Museum department** or a **Period**; more works load as you scroll. The works show as a grid of pictures, two across on a phone, and **Yours** marks those already in Your artwork. Tap a picture to open its sheet: **Add to My selection**, **Show on TV**, [**More like this**](#discovery-and-more-like-this), **Add to a playlist**, **File in a collection** and the museum record, with the size and rights; **Back** returns to the grid where you left it. To act on several pictures, press **Choose**, or hold a finger on one: the boxes and a bar appear, and **Back** leaves. The bar has **Add** (those you do not have yet), **Playlist** and **File** (their panels also take a new name; the works join My selection) and **Show**, for one picture only, which asks which TV when there are several. You stay where you were in the grid, the progress shows at the bottom, and **Yours** appears at the end; a picture that could not be downloaded is said and can be added again. Without JavaScript, each picture keeps its facts and buttons under it. It shows the museums turned on in Household settings, with your content filters, and stays empty until the first night has passed.
- **Find art** imports public-domain images from museums.
- **Find art** searches every museum turned on in Household settings. The filter chips above the results choose the **Museums**, the type (**Painting**, **Photo**), the **Period** (from and to a year), **Artist name**, **4K**, the **Orientation** and the **Content**. By default, only 4K landscape works show. A cross takes one filter off, **Clear all** goes back to the defaults, and the filters stay in the page address. A work whose size, date, type or artist is unknown is left out by a filter that needs it. Cleveland and Chicago have no 4K images. With no type chosen, the Rijksmuseum and Wikimedia Commons show paintings only: choose **Photo** to see their photographs. On a phone, the filters are behind the button next to the search field, which says how many are active; open, they all show, and each comes off with its cross.
- **Find art** shows the results as the grid of **Explore**, two across on a phone, and works the same way: **Yours** marks what is already in Your artwork, a picture opens its sheet (without **More like this**), and **Choose**, or a finger held on a picture, shows the boxes and the bar with **Add**, **Playlist**, **File** and **Show**. A flagged work says why on its picture. On a wide screen you can also show the results as a **Mosaic** or a **List**; the list keeps each work’s facts and buttons beside it. One folded line says how many museums answered and which page you see; a museum that is **slow** or **unavailable** shows in that line, and unfolding it gives the words searched and each museum’s answer. Works are added in the background, one at a time, with their progress; one that fails does not stop the others. The chosen works stay chosen only when the server refuses the action: choose them before you change page, view or filter.
- **Save this search**, under the search field, keeps the words and filters of a search under a name. **Saved searches** lists them, shared by all TVs: tap a name to run it again, or use **Rename** and **Delete**. Deleting a search keeps the works already added. A saved search remembers its place, so that automatic artwork can later take its next work, one that was never in Your artwork and that you did not choose to **Never show again**.
- **Photograph period** shows when **Photo** is chosen: **Old (before 1950)** or **Modern (1950 and later)**, by the date of the work. A photograph whose date is unknown, unclear or on both sides of 1950 is left out. A page may then hold few works, or none: try the next one.
- **Content filters** hide **Nudes** and **Violence and macabre**, chosen separately for paintings and photographs. By default, paintings hide nudes, and photographs hide both. Set them on the Household settings page (**Artwork rhythm and filters**) or for one search with the **Content** chip. A work whose content, type, size or licence is uncertain is hidden too. Under the results, **show** brings back the hidden works with the reason. The filter reads titles and museum subjects, not the picture. In a still life that is not a photograph, dead game, skulls and vanitas do not count as violence; in a photograph they do. Point at a reason badge to read the word that raised it. Cleveland and Getty give no subjects, so **Find art** hides all their works, as it does the Rijksmuseum works that have none. **Explore** shows the works without subjects, unless their title is flagged; the larger view then says that the museum does not describe the picture. **Discovery**, **More like this** and the playlists that fill themselves never choose them.
- **What Art Frames never chooses by itself:** a work whose title or museum subjects carry a racist insult, or show slavery or segregation. **Discovery**, **More like this** and the playlists that fill themselves leave it out, always; there is nothing to set. **Explore** and **Find art** still show it: there, you choose.
- Art Frames can pick every piece you add. To leave one out, turn on **Paused** on its page.
- **Continuous artwork**, at the top of **Schedule**, lists **My selection**, **Discovery** and every playlist with a switch. While a playlist is in its dates, it is named and the others wait. It is the same list on every TV, and it is there without any layout. The **Playlists** page shows each state, with **Set in the Schedule**. See [Who decides what the TV shows](#who-decides-what-the-tv-shows). The rhythm (how often the artwork changes, and in which order) is on the Household settings page, under **Artwork rhythm and filters**.
- **Playlists**, next to **Find art**, gathers works to play, shared by all TVs. In **Your artwork**, choose works, then press **Playlist**; in **Find art** results, press **Choose**, then **Playlist**. Or type only a name, such as « Noël », under **New playlist**: Art Frames saves a search on that word in every enabled museum and fills the playlist from it, picking at random, 4K works only, with your content filters. It looks for five works as soon as you create it, shared between your keywords, so that it can play at once; the page then says how many arrived. A few common French words are asked in English; any other word is asked as typed. Edit a playlist to give it a **period** repeated every year (it may cross New Year, such as 1 December to 6 January) and to choose the saved searches that feed it. During its period a playlist replaces every other source; two overlapping periods take turns. **Dates (option)** says what it does out of its period. **What it is made of** lists its followed collections, museums and themes, chosen works and keywords. Under **Choose collections**, check the collections to follow: the playlist plays all their works, and those you file in them later. Each work says where it comes from; take out a work of a collection in the collection itself. Under **Choose museums and themes**, or as you create the playlist, pick a museum or a theme of **Explore**, such as Rijksmuseum or Venice: no keyword is needed. Each of its turns brings a work you do not have yet, at random among those Explore has gathered: wider than high, 4K, with your content filters. Its own works, its searches, its museums and its themes take turns. Its new works are **Discoveries**: **Keep** or **Never show again**. While a playlist has nothing to show, **My selection** shows. A playlist’s discoveries are kept as long as the playlist exists. Its works stay in **My selection** too. A TV's **Now** page names the playlist and until when.
- With two TVs or more, the card says that its list is the same for all TVs, and **This TV plays something else**, in that card on that TV’s **Schedule**, gives this TV its own choice of **My selection**, **Discovery** and playlists instead of the household’s. It wins over a playlist’s period and switch, shows at once and keeps the TV’s schedule: its layouts still show in their hours. The TV’s page then says **This TV’s setting**. **Like the whole household** gives it back what plays at home.
- On a piece’s page, open **Framing** to set the crop, the zoom and the **Mat**. A mat is a border of up to 10% of the screen height, in any color.

Changes save automatically after a short pause. Art Frames keeps the original upload.

With a mat on, website content stays inside the painting opening. To turn mats off on one TV, open **Display settings** → **Mats** → **No mats on this TV**.

## Now

The **Now** page (`/tv/<id>`) shows, from top to bottom on a phone:

1. One line that starts with **Automatic** or **Chosen by hand**, then says what is on the screen, until when and what comes next. After a choice by hand, **Back to automatic** ends it. During **More like this**, it names the radio, until when and what comes back.
2. The picture, then the work it shows, with **More like this**, or the buttons of the radio that plays.
3. The **Show now** block. It stands on the right of the picture on a wide screen.
4. Short lines: **On the TV**, **Room** (with a sensor), **Health** and **Turn-on time**.

**Show now** has three tabs. Tap one item and the TV shows it:

- **Artwork**: the works of **My selection**, with a filter by title or artist.
- **Playlist**: one of your playlists. At each change of work, the TV takes one of its works.
- **Layout**: **Artwork** or an installed layout. A layout that needs setup opens its settings.

**For how long?**, under the tabs, is already set to the next change of the schedule (or 4 hours). You can choose **For 1 hour** or **Until I resume** before you tap. The block shows only for a paired TV.

On **Home**, the **Show now** menu of each TV offers the same three in the same order, then the duration. Its list of works also holds your discoveries.

- **Check** asks the TV what it shows. It never wakes the TV.
- **More actions** → **Turn on now** wakes the TV. It shows only when the TV has a MAC address.
- **More actions** → **Preview first…** opens a preview. Choose a layout and select **Make a preview**. Then select **Show on** *TV name* to send that image. The schedule holds it until the next change.

A send succeeds only after the TV reports the new artwork as selected. If it does not, Art Frames says so and keeps the previous upload on the TV. If someone changed the picture on the TV, the page shows what the TV showed at the last check.

## Display settings

The **Display settings** page (`/tv/<id>/picture`) controls how the TV looks in Art Mode. The TV must be on in Art Mode. These controls never wake the TV.

- **Read from TV** reads the current settings.
- **Look** sets the color temperature, the brightness, the TV's light sensor and the mats in one step. Select **Apply**.
- **Brightness** sets one level. With a room sensor on, the sensor sets it instead.

Under **Advanced**:

- **More picture settings** shows the **TV light sensor**, **Sleep After**, **Motion sensitivity** and every Art Mode setting that the TV reports.
- **TV details** shows the model, the firmware and the Art Mode API.
- **Tests** has controls for testing a TV only:
  - **Screen power:** **Try the power-off key**, **Read TV power** and **Turn screen on**.
  - **Soft blank:** **Blank the screen** shows a black image at the lowest brightness. **Undo blank** puts the picture and brightness back. While the screen is blank, Art Frames sends no artwork.
  - **Standby image test:** checks if the TV takes a new image while its screen is off.

## Activity and the command queue

Buttons that contact a TV do not wait on the page. Art Frames adds the command to that TV's queue and shows "Queued" at once.

- Each TV runs one command at a time, in order. A command waits for a running scheduled update to finish.
- If you press the same button again while its command is last in the queue, Art Frames does not add it twice.
- A TV holds up to 10 waiting commands.
- A result where the TV did nothing, for example because it is asleep, shows as "Not done".

Open **Activity** in the top bar to see what runs now and what waits. You can **Cancel** a waiting command. Activity also shows the last 100 results. The queue lives in memory, so a restart clears it.

## More than one TV

Use the TV selector in the sidebar to switch TVs, or **Add TV** to add another Frame. One server supports up to eight TVs.

- Each TV has its own pairing, schedule, previews and history.
- All TVs share the artwork and the layout settings.
- Each TV gets a different painting each day when you have enough artwork.

## Turn on at a set time

Art Frames can turn a TV on at a set time. Set the **Turn-on time** on the **Schedule** page.

Set up each TV first:

1. On the TV, turn on **Power On with Mobile** and **IP Remote**.
2. In **TV settings** → **Address**, save the TV's MAC address. **Find TVs** can fill it in.

Art Frames sends Wake-on-LAN, then waits for Art Mode before it uploads. Normal refreshes never wake a sleeping TV. If the TV does not confirm the wake, Art Frames tries again for a short time.

In the ten minutes before the turn-on time, Art Frames prepares the picture with that time as its clock. So a layout that starts at 07:00 is ready for a 07:00 turn-on. The previous painting can show for a short time while the TV starts.

See [Samsung's IP-control guide](https://image-us.samsung.com/SamsungUS/samsungbusiness/tv-ci-resources/Samsung-IP-Control.pdf).

## Settings and the room sensor

For the layout schedule, the room sensor and TV address recovery, see [Configuration](configuration.md).
