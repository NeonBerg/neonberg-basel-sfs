# 2016\_10\_04 FM Training.transcript

- Category **training_transcripts**
- Source [FR Infos/2016/2016\_020\_FM Training/2016\_10\_04 FM Training.transcript.srt](../../../../SFS_HackApertus_Basel_2026/FR%20Infos/2016/2016_020_FM%20Training/2016_10_04%20FM%20Training.transcript.srt)
- Extraction status **indexed**
- Filename date hint 2016-10-04
- Source folders 2016 / 2016\_020\_FM Training

## Extracted evidence

### 00:00:00,000–00:01:20,180

```text
As mentioned, the only possibility to communicate is the chat right now.  We cannot hear you, but it's better for everyone when everyone is muted.  Okay, so welcome to the FM Rufnaf training, which has been prepared from [redacted] and me right now.  So the target of this training, as you can read there, is to learn how to find products, and not only products, also assemblies in Rufnaf.  For sure, we will show you what is Rufnaf and how to handle it.  Then use Rufnaf as source for FM, wind uplift calculations, in our software roof calculator.  And to be able, everyone should be able afterwards to make an FM accepted wind uplift calculation for euro.  And we will explain what we mean with FM accepted.  You see here there are 19 registered people, so that's a lot.  Some, we see that there are 15 logged in.
```

### 00:01:20,480–00:03:27,460

```text
Some are together, so I think all 19 people are here.  Welcome again.  This is the schedule of the training today.  We will have a short theory part in the beginning about some basics of FM calculations in Europe, which I will do.  Then, how is the setup for FM calculations in the roof calculator?  These are the two short theory parts, and then we go live into the Rufnaf software, which you can go in through internet, and we show you how to search for assemblies in Rufnaf.  After that, we will have a 15 minute break, and again, we go into practice, we show how to transfer any FM assembly you found in Rufnaf into the roof calculator database, and also how to calculate.  We will do a live demonstration of a calculation example with the roof calculator software, and if possible, for sure we will try to answer your questions also, if this is possible in this setup with the training.  The length, it's intensive as I mentioned, probably we will need more than two hours, maybe even those three hours, but the end will be latest at 12 o'clock.  So, we will jump into the first part, the theory part, FM calculations in Europe, and I can tell you this is a little bit different setup than it is in USA, and the reason there is, there are a few problems FM and also we all face in Europe.
```

### 00:03:27,840–00:05:59,400

```text
One is that every buildup at FM, there is used US steel deck in there, but the US steel deck does not match either the strength nor the geometry of the European steel deck.  It's a completely different steel deck, and also materials used in FM tests very often are not available in Europe, for example, the insulation or the mentioned steel deck.  There is an official statement from FM Europe, that adjustment calculations must be performed, we will show you how to do that.  At this point, FM, these are phrases from FM, they move from FM approved to FM accepted systems, so in Europe we more or less speak from FM accepted system.  So, what is the difference?  An FM approved assembly is good for use on any suitable, insured location worldwide.  Important oil components, such as substrate, vapor barrier, insulation, fasteners, membrane, and also the patterns, must be 100% in line with an assembly listed in roof nav.  And what about FM accepted assembly, FM accepted assemblies are related to a site-specific assessment, and it is at the judgment of an FM global engineer to allow or not allow on case-by-case basis.  So, this is a little bit different, this FM engineer can accept deviations from the roof nav assembly, as, for example, different steel type or different insulation, and in Europe, more or less, this needs to be done.  So, the FM engineer can accept wind load calculation, that can verify the system safety, even, so that's a mistake, even so, the pattern does not confirm

this needs to be done.  So, the FM engineer can accept wind load calculation, that can verify the system safety, even, so that's a mistake, even so, the pattern does not confirm to 100% with the pattern in roof nav for the assembly.
```

### 00:05:59,960–00:08:00,440

```text
Also, this needs to be done, because with our steel deck, for example, we cannot make the same pattern than the US steel deck, where the FM test was done.  The requirements for FM accepted systems, the components must be tested as a system, according to FM standard 4470.  It's also important, tests according European test standards, regarding ATAC-006 or EN-16002, they are not allowed.  Also, requirement is the total safety factor should be minimum 2.0, and the results of the FM test need to be considered in the wind uplift calculation.  Also, this we will, we will show you how to do.  So, this was short theory part of FM calculations in Europe and the difference to USA or even rest of the world, and now [redacted] will show you the setup of FM calculations  this roof calculator, also the tearing part.  Okay, good morning, together also from my side.  Yes, it's regarding the setup of FM calculations now in the roof calculator.  So, how is it set up, when we make calculations with our software?
```

### 00:08:01,560–00:09:16,600

```text
So, first, we take the wind speed map for Euro according to FM requirements or regulations.  This is the recommendation.  Our recommendation is to take this as a first priority.  We have seen that there are countries where this wind speed map is not, let's say, is not defined.  There are no wind speeds in different countries.  Then, you can take the wind speed map of the national annex of your national annex of the Euro code 1.  This is, our recommendation is to take this map as a second priority.  Then, the partial safety factors are according to FM regulations.  So, [redacted] mentioned before that the total safety factor is 2.  The minimum total safety factor is 2.0.
```

### 00:09:18,680–00:10:42,280

```text
Then, the pullout and the pullover values are according to ETAC-006.  And these values are already defined in the software, in the roof calculator.  So, the pullout and the pullover, yeah, you don't have to do anything with these values.  However, the pullthrough values, these are according to the FM rating.  And here, we make a conversion from FM rating to the pullthrough value in the roof calculator.  I can show you, we show you afterwards, how this conversion works and how you can do that.  And as a last point, the roof zones, they are according to Euro code 1.  This means the inner field, which is partly, yeah, not all the time you get an inner field.  Then, a field zone, a parameter zone and a corner zone.  You get according to Euro code 1.0.
```

### 00:10:42,280–00:11:32,120

```text
And not according to FM.  But this is also defined in the FM regulations.  Okay, this is important to know.  When you make calculations in the roof calculator, FM calculations,  we use this setup, which you see on this side, on this slide here.  Okay.  That's it.  Okay, then we go into the assembly search in RoofNav.  So, maybe some short information.  What is RoofNav?
```

### 00:11:32,920–00:12:37,400

```text
So, it's a complementary tool from FM approvals that provides access to the most up-to-date  FM-approved roofing products and assemblies.  So, we will take RoofNav also as a source of the most up-to-date products and assemblies in there.  So, whenever you ask, is this product FM-approved or disassembly and so on,  then go to RoofNav and it will be every time up-to-date in there.  So, when do we need RoofNav?  You will need it.  We will need it if we search for FM-approved products, but not only products.  Also, if we search for FM-approved assemblies, which is even more important than the single product.  But also, and also important as well, you can also check if competitors are FM-approved,
```

### 00:12:37,400–00:13:36,760

```text
if they have FM-approved products or also FM-approved membranes.  This is also an important point and we will need it also if you need any details  about these FM-approved products or assemblies and systems.  And for sure, if you want to make an FM wind update calculation.  So, we will switch now to the live RoofNav system.  Maybe to mention here the training documents and also the guide, what we are doing right now,  you will find in the internet or you can download on the GoToTraining site.  It was already in there, maybe you have already downloaded it.  And we will also make a video from this training and you will find it also at the same place.  Or you can contact us for sure.
```

### 00:13:38,600–00:14:50,360

```text
I also inform you there are some more related documents.  That's the FlatRoofInfo 2016-13 where all FM-approved membranes are in with ISOWELT.  So, that's it's also good always good to know which membranes are approved in this case with ISOWELT.  And there is also an FM quick start guide which also shows in a similar way  than we do it today in a paper how to use RoofNav.  So, we will switch now to the live system.  So, this is the login page.  If you do not, if you are not already, if you're not already registered, you have to register on this  button here and then you can come to a register page, you fill in your details and register.  You will get a password and then you have access to RoofNav.
```

### 00:14:51,160–00:16:07,240

```text
You will have access like we already have here.  There is no difference.  So, I give in my access.  And you are here.  So, we do not use my projects and we only use it from this page today.  We will show you the part of the product search and more important, the assembly search.  So, we only, there are more possibilities but many of these possibilities are also related to FM approved  system or to specific US needs.  So, first, I will show you very briefly.  If you only want to know which products are FM approved, you can go into product search.
```

### 00:16:08,200–00:16:55,240

```text
And the logic afterwards is always the same and we will go through now a few times.  And if you afterwards try it yourself, you will very fast learn the logic of the system.  You can type in here the company.  So, we go for SFS and it starts also already with a proposal here but you can also click the  glass, magnifying glass here and do the same.  And you will see the same companies.  There, we see SFS Intech RBA.  That's Sweden.  This is Herbruck.  This is Leeds.
```

### 00:16:56,120–00:17:29,960

```text
And this is Via Missing.  This is US, SFS US.  There are only products behind at Herbruck and Via Missing.  It's a little bit confusing and I asked about this but Sweden is in here because products from Sweden  are FM approved also.  So, there is an audit manual behind.  That's why it appears here also.  The same is for Leeds.  There are also products from Leeds FM approved.  But the products are behind Herbruck.
```

### 00:17:29,960–00:18:17,400

```text
So, we go for Herbruck in this case.  We leave it like this and we go for Search.  Here we go for Search.  And you will get all FM approved products from Herbruck.  Here you see there are 32 records.  And there are 20 on one page.  You could make also 50 and then you have all 32 records.  Or you leave it at 20 and then you can switch to the second page here.  And you have the rest of this 20.  So, these are products which are somewhere in any assembly in.
```

### 00:18:19,640–00:19:12,920

```text
That's often useful to know.  But what we will show you today is the assembly search.  So, we can leave this and we go to the assembly search.  We switch here right away to Specification.  We do not need to fill anything in here.  We go to the specifications here.  And there you have, you can choose several points.  What we need  is mostly is any cover.  And also here, you know, you have many, many choices.
```

### 00:19:12,920–00:19:43,080

```text
But we will reduce it now.  What we will need most.  Most we have a cover single ply.  So, we click on this triangle here.  Covers.  Go to the single ply.  And then you can, with the mouse, click on it and put it to the right side.  Because in our assembly, there is a single ply in.  We can close it again.  We do not need to put in the insulation.
```

### 00:19:43,800–00:20:40,360

```text
We put in the decking.  And we go for the steel deck.  And to, I can tell you, to 99%, you do not need anything else than this.  Steel deck, or maybe if you have a concrete deck, then you go for the structural concrete.  That's all.  For sure, we need a securement.  And here we take the securement, not the self-securement, and put it in here.  Okay, now we have chosen any cover, a steel deck, and any securement.  You can switch now with this, and maybe it's better to bring the securement into the middle.  Now, I have into the middle because we have above the cover, securement, and the steel deck.
```

### 00:20:42,280–00:21:27,720

```text
Now, you need to map the securement.  You see this sign map here.  You need to map securement, and then you get the other layers.  And it's asking from which layer to which layer.  In this case, it's rather clear.  We secure from the cover to the steel deck.  And then we click to map securement.  All this is described also in the manual, which we have forwarded to you.  So, now we want to choose a cover.  We say there is a flag membrane.
```

### 00:21:28,520–00:22:17,080

```text
In this example, a flag membrane included in this project.  There is only one company for flag, so we choose that.  Again, we could do it also this way and put in flag here.  Go for search, and then you come to the same, and you have flag in here.  Everything else, we keep open.  That's the approach you anyway have to do.  Not to go with too much detail in there, because then you will find zero results.  Start it open.  So, we only say, yeah, we have a flag membrane.  That's it important, then push a save button.
```

### 00:22:19,560–00:23:04,600

```text
Okay, we have a flag membrane.  We have secured the cover to the steel deck, but we need also a securement.  There we want an SFS product.  We know now we want it from the European approval.  And we keep it open, and we say save.  That's it for now.  We have a flag membrane with an SFS fastener on a steel deck.  Let's see what we find with these combinations.  And we see there are 51 records.  And 51 records is not easy to handle.
```

### 00:23:05,400–00:24:12,600

```text
Actually, I would say it's too much to handle, so we need to narrow it down.  So, we go back to specifications.  And now we say, okay, it's a TPO membrane from flag, and this you can select here.  There is material.  So, we select, there are different possibilities.  We select the TPO material, because we know it's a TPO included.  And we also know we want to make an ISOVALT system in this case.  So, on the securement or the SFS intake, we can do it this way.  We know that the trade name of all ISOVALT products is FI.  So, we can put in here FI.
```

### 00:24:14,520–00:25:16,840

```text
If we know the exact code, then we can also switch from here to exact.  But this is a little bit tricky or dangerous.  It needs really to be exact every number in here.  So, I like it more begins with, I know FE is always correct and save button.  Now, we have narrowed it down to a TPO membrane in an ISOVALT system.  Now, let's search again.  And we see we have only three products, or we have three in here.  The difference, sometimes you see already a difference here.  Those have different ratings, 75, 150, and so on.  And now you can put on the assembly number.
```

### 00:25:16,840–00:26:05,800

```text
You can push this with the mouse.  And then you see even more details of this buildup.  Again, the wind uplift rating.  There are some membrane-specific inputs like internal fire and so on.  And here you see the exact membrane.  So, this is a flag EPPRSC membrane.  And if everything is correct, you should find this membrane also on our info 2016-03 because we made  an FM approval in the ISOVALT system with exact this membrane.  You can also get even more details.  You can always view in here with more details.
```

### 00:26:05,800–00:26:56,200

```text
So, for the membrane, you see the max width in this case is not important because it's a field  fastening system.  The width of the membrane and field fastening is not important.  Minimum thickness, maximum thickness, reinforcement, and so on.  Some more details.  And you see also the securement details.  So, in this case, it's the full metallic.  It's the FEP 6.8 TPO plate with BS 6.1 screw, but also the sleeve system.  And also here you can view some more details like, and this is important also,  like the spacing of the fasteners.
```

### 00:26:56,200–00:27:41,960

```text
In this case, it's a 24 inch by 48 inch spacing.  So, this is important for the calculation afterwards also.  Yeah, that's it more or less.  Then you see a lot of possibilities on the insulation.  We learned that the insulation is not often very important there.  And we see also this is done on steel deck.  So, you could now go back.  You could change it.  For example, we're good in time.  You could change it to concrete deck.
```

### 00:27:41,960–00:28:14,200

```text
We can do that also.  So, we say, okay, it's not a steel deck.  Or we have also a concrete deck.  So, we go in here.  No, that's wrong.  Save this.  We can remove the steel deck.  And we have here the concrete deck.  And we can put in the concrete deck.  But now you see there is something wrong with the mapping.
```

### 00:28:14,200–00:28:43,560

```text
So, I think this should be done.  We do this again.  So, we say cover, single ply.  That's correct.  But we fix into concrete.  We map it again.  Okay.  Now, we have a flag TPO membrane into concrete deck.  We also have three assemblies.  You see deck type structural concrete.
```

### 00:28:44,200–00:29:20,440

```text
And if we take the detail.  Yes, we have in here the TIT25 fastener.  Also rating 90 in this case.  And pattern 24 by 48 inch.  So, you see you very fast get used in all this.  And we go back to specifications.  And I change it back to steel deck.  Which we will need afterwards.  So, I get back again.  Include the steel deck.
```

### 00:29:23,240–00:29:57,960

```text
Map it again.  To the deck.  Map the securement.  And we are back again.  And what is the deck?  Substrate.  Okay.  Okay.  I read from [name] that it's very small.  Not good to read it.
```

### 00:29:59,960–00:30:38,840

```text
I'm not sure.  If we can do that.  Oops.  Okay.  Thank you [name].  It should be better now.  I think this is better now.  So, we keep it at 125 percent.  We are through this.  Faster than expected.
```

### 00:30:38,840–00:31:32,360

```text
So, that's fine.  So, we can switch to the next point.  And we'll afterwards make the break.  So, how to transfer an FM assembly into roof calculator?  [redacted] will show now.  Okay.  Okay.  Okay.  So, yeah.  [redacted] has shown us how we are searching for the correct FM assembly.
```

### 00:31:33,320–00:32:46,360

```text
And if we keep on on this example with the flag TPO membrane.  Fixed into steel deck with the Isovelt system.  We get these three assemblies.  And, yeah.  If we look at the details of the assemblies, we see here the wind uplift rating.  We see also this information about the row spacing.  This means the distance of the rows, of the fastener rows.  And the distance of the fasteners itself from, yeah, in between the steel deck.  And what we do now is take these three or check these three assemblies and ratings.  And define which out of these three we, with which assembly, we define the design value in the roof calculator.
```

### 00:32:46,360–00:34:09,240

```text
Therefore, it's necessary in the first step to make a note on a paper, on your personal note.  And this is about these assemblies.  So, I make a note about, if we look at the first one, again, we click in here, we have a rating of 75.  So, I make this note, we have a row spacing of 24 inch and a center spacing of 48 inch.  So, I write it down and I do this with all three assemblies we got.  I click to the second one.  I know here the wind uplift rating is 75.  And again, the spacing, the row spacing is 24 inch and the fastener spacing is 36 inch.  I also note this on my paper somewhere.  Then, the third assembly.
```

### 00:34:10,040–00:35:02,760

```text
This is with a rating of 150.  You see it also here.  And I click into the details.  I get row spacing 24 inch.  On center 18 inch.  So, very small here.  Okay, so we have now these three data with wind uplift rating, row spacing and center spacing or fastener distance.  And we check now which one out of these three we use for the roof calculator.  Therefore, I go into the software.  I have started the roof calculator.
```

### 00:35:03,960–00:35:48,600

```text
Then, maybe we can also here.  I don't see anything.  Okay, it's not possible.  Okay, it's quite small.  But anyway, it's possible to also show it.  So, we go to manage database.  This just can be done by the database administrators.  So, it's not for this is not possible for all users.  Just the database administrator can do this what I show you now.  Okay, I click here.
```

### 00:35:48,600–00:36:54,440

```text
Okay, I click here.  Then, I click again to manage membranes.  And then, we see all the defined membranes which are included.  And I go to the membrane type flag on EPPRSC.  It's already in the roof calculator.  If we talk about Isovelt, we usually use the widest membrane widths.  In this case, it's 2.10 meter.  We click on plate and or cube which means plate or sleeve.  And then, we see here the list of all pull-through values which are already defined in the roof calculator.  This is according to EN 16.002 which means this is according to our wind uplift standard.
```

### 00:36:55,400–00:38:03,000

```text
And here we have another, an additional row which shows the characteristic value according to FM.  And this is exactly what we want to fill in.  We have, so we have, let's say in our example, we have a field fastening system with sleeves.  So, I go, I edit exactly this FIP 16.0 stress plate plus FIR 20 sleeve.  I click to edit.  And then, you see on the left hand side, this is the characteristic value according to EN EUR code or  standard for wind uplift test.  And this on the right hand side, this is for FM calculation.  First, I click calculate FM.  Okay, I get a new window.
```

### 00:38:03,640–00:39:27,160

```text
And here, I can fill in, I can check which rating I use for the design value at the end.  You know, we have before, we had three ratings.  And now we check all these three ratings and check how the design value are, the resulting design values.  Okay, I start with the first one.  This had a rating of 75.  Yes, then we had a row spacing of 24 and a center spacing of 48.  And I go now to calculate and you see it's an automatic calculation function behind.  You see, the design value, the resulting design value is 2670 newton.  Okay, this is, I also make a note of this design value with this FM assembly.  So, I note down 2670 newton.
```

### 00:39:29,000–00:40:15,480

```text
Then, I do the second assembly.  I calculate the second assembly.  This has also a rating of 75.  I don't change it.  I have a row spacing of 24.  I keep it and a center, so a fastener distance of 36.  So, I calculate the design value again.  And this is 2002 newton.  I also make a note on this assembly with 2002.  And now, I calculate the third assembly, FM assembly.
```

### 00:40:16,200–00:41:14,200

```text
This has a rating of 150.  Then, the row spacing is 24.  And the center spacing is 80.  And then, I calculate.  And you see, in this case, it's also 2002 newton.  I make also this note, 2002 newton.  Okay.  So, I have now three characteristic values, three results of characteristic values, which came from our FM rating.  And what I do now is take the one with the highest resulting characteristic value.  And this was the first one, this was the first assembly.
```

### 00:41:14,360–00:42:12,120

```text
So, what I do here is go back to the roof now.  So, maybe we need to add or explain.  You can take any value, any resulting value, basically.  Any value is okay.  We take the highest to get the less possible fastener amount.  And then, it's accepted, it's proven that it works well, but you can take also another value.  But if you do not take the highest value, you get more faster than it.  Sometimes that's also good.  Okay.  So, what I do now is, here we have agreed to take this assembly as a base for the FM design value.
```

### 00:42:12,680–00:43:53,480

```text
So, I have copied this assembly number.  I go back to the roof calculator and here I have a field where I can fill in the copied assembly number.  The wind uplift rating was 75, the row spacing 24, and the center spacing was 48.  I click again to calculate and here we get this 2670 Newton again.  And now I want to integrate this value into the roof calculator with the function insert result.  I click here and I see I come to the forward or to the window which was before.  So, yeah, the software shows me now the characteristic value, the assembly number, and now I click to update.  I want to update the roof calculator with this new value.  Okay, and now you see here in this list there is with Isevelt sleeve system there is an additional characteristic value for FM.  And this is now the preparation, let's say, for the roof calculator is now done.
```

### 00:43:54,200–00:45:16,200

```text
You are prepared now to calculate an FM project in the roof calculator.  That's it.  So, we close this window and we are still in the database mode here.  We have defined now the correct value and we are prepared to start a calculation.  Okay, so this was, let's say, the second important step in this whole process.  So, first, the assembly search in the roof now, the second one, the integration of the FM assembly into the roof calculator database.  And the last and third step is the calculation of this project.  Okay, so we propose to make a break now.  If you have, if you're on a team, you can discuss a little bit.  Um, [name] has a question.
```

### 00:45:16,200–00:46:09,880

```text
Is it necessary to select the insulation?  No, it's not necessary.  We, we, we, we don't do it.  It's, it's...  You can even search here only for, for the cover, for the membrane.  You can also search here only for the, for the products.  Normally, we do not put in the insulation here.  We have not too much experience also to do this, but most FM engineers, they do not need, they,  they, they, they are happy even with, with this, because we really have an assembly here.  We found an assembly which is tested at FM, the membrane with this fastener in this substrate is tested.
```

### 00:46:09,880–00:46:52,840

```text
And, and, and, mostly this is, this is enough.  Yeah, there are some information about insulations here.  Then, but questions will arise.  What is, if there is no Durock 037 available or no hard rock?  We have a different insulation.  The questions will start and so on.  We say, we say, we say this is FM accepted.  What we do, what we showed right now.  If it's, if it's, if you want to go for FM approved and everything exact,  then yes, you need probably to also select the insulation.
```

### 00:46:53,960–00:47:42,520

```text
And, but then you also need to consider the pattern from the FM test and, and, and some more points.  But, we show how, how we make it in, in Europe as an FM accepted system.  I think you're much better with, with what we show here, than 90%, which is done right now outside,  on site.  Okay, so let's make a break until 10.  And, and we will continue at 10 with the training.  Thank you, bye.  Cool.  Gott, der ist nicht ein Weg.  Ja, ich finde ja, mein Gott.
```

### 00:47:42,520–00:50:18,360

```text
Aber, ich glaube, der ist gut.  Ich glaube, der ist gut, ne?  Ah ja, der ist gut.  Thank you.  Okay. Hello again. It's 10 o'clock. So we will continue with the training. We are still ahead in time, which is good.  And we will show now a calculation example from beginning to the end, how to calculate FM accepted project.  And we have chosen now a different example. You see it on the screen, the example. We've chosen a Zika plant or let's say we have a project and you know a Zika plant membrane is involved.  If in the project it's still open, it's not sure if it's a Zika or a flag or someone else. Yeah, you can do it with every membrane. So that's no problem. You will get, you can search for the assembly and put it into a roof calculator and do the calculations with the membranes.  In this case, let's say we know Zika plant is involved. We know from Zika, the 15G, that is an FM approved membrane in the isovelte system.  In this case, we have chosen the isovelte system from our side. In this case, we have a concrete substrate. And for the calculation, we also need some more details like the insulation, which is 18 centimeter mineral wool in this case.
```

### 00:50:18,360–00:52:27,360

```text
It's in Paris. It's in Paris and the height is 15.7 meter. We make an easy roof, rectangular roof, 26 by 54 meters in the terrain category 3. So this is, this is given and we start now. It's also given that it is an FM project.  So that's why, that's why, yeah, we start again with Mr. Rufnav, it was wrong, going in here to Rufnav.  So we made our login. We are again at the assembly search area, which is empty. And we start now. Okay. We go to assembly specifications. Covers. It's a single pipe cover.  We close this again. We have, as a deck, we have a concrete deck. So we put in here structural concrete.  And we need a securement and I can put it in the middle right away.  Okay. We can now map the securement again. That's from cover to the deck. Okay.  We know this is a seeker membrane. So we can search for seeker and it will pop up here.  We see there are various and this is a little bit tricky. Maybe you need to search before if you are not sure.  But in this case, it's, it's the seeker service AG, BU contractors.  There is the seeker plan 15G in. I think you see a little bit more here.
```

### 00:52:27,360–00:54:34,360

```text
Because this is, this is, this is Zurich mentioned. Zurich, Switzerland. Manufacturing. This is a little bit confusing.  You need to know that this is seeker services AG.  Yes, you can do the, you can go to product search and search the products behind seeker services AG.  If seeker plant, if it's really in there. Anyway, if you are wrong, we will get no result.  We will see it anyway also there. Now, we can put in seeker plant because we know this is a seeker plant membrane.  And we could also choose here PVC. When I find it here, here is the PVC. Okay. That should work fine.  The securement. We have the SFS. There we know it's the fastening system. And again, it's ISOVALT. It starts with FE. And we save it. That's it. We go to search. And we get two assemblies. And we can.  We can play around a little bit. We can say, okay, do we have, beside ISOVALT, something with, with seeker.  So we can put out this FI here. Save it again. And say, okay, what happens now? And we see, we have a lot of assemblies with the seeker membrane basically.  If we check any assembly here. Yeah. It's the IR plate with some US fasteners. In this case, deckfast. It's a little bit strange. We probably do not have those fasteners here.
```

### 00:54:34,360–00:57:57,360

```text
It does not help us really. We can check another assembly. Yeah. We are on concrete now. We do not have a European assembly on concrete. There are a lot of these, these deckfast things. So we are not really happy with, with all these. So we say, we know, we know that we have a,  we have a, we have something on concrete. Again, we put in the FI. Should also work with TI. TI fastener.  And we see, again, these two assemblies. We check it. Okay. We see, it's also possible that there, there are several membranes included. But we find the seeker plan 15G as well. So this assembly is fine.  And our products in our, the, the iso-wild system with the TI fastener. Also fully metallic and also in a sleeve system. And here we have our details. And we can continue now to take these details. We are happy with these two assemblies to convert it to the roof calculator.  So, [redacted] will show that again. So we make it a, the whole process for a, for a FM accepted calculation. We go through now. Okay. Um, now the first step is to look at the details. So I click into the assembly.  And we make our note, again, of the first assembly. So the wind uplift rating is 75. And the spacings are 24 of row spacing and 48 of center spacing.  And we make this note of the second assembly as well. I go back and select the second assembly.  This is a wind uplift rating of 90. And the spacing is 24 by 36 inch. I make this note of the second assembly as well.  Good. So I now change into the roof calculator.

assembly.  This is a wind uplift rating of 90. And the spacing is 24 by 36 inch. I make this note of the second assembly as well.  Good. So I now change into the roof calculator. And do the same process again. So I go to manage database. Then manage membranes.  I choose the Sicaplan G membrane. Sicaplan G. Here you see the different width. It's with 1 meter, 1.54, 166 and 2 meter. We use the 2 meter one.
```

### 00:57:58,360–01:00:30,360

```text
I click to plates and you see there is no characteristic value defined for FM. So we have selected the field fastening system, iso-weld sleeve system.  I add it here. I go to calculate FM and now I fill in here the data of the FM assemblies.  The first one was 75, 24 spacing by 48 and I get a result of 2670 Newton.  The second rating was 90 with spacing 24 by 36. I calculate this and get 2,403 Newton.  Again, we take the one with the higher design value, or sorry, with the higher characteristic value.  So this was the first one, which means a rating of 75, row spacing 24 and fastener spacing 48.  We calculate and now I have to fill in the correct assembly number.  I go into GrooveNav. I choose this assembly, copy it and fill in this number.  Here, I insert the result and up here you see the new characteristic value, the assembly number and I update this new pull-through value.  So we have now defined a characteristic pull-through value between the membrane and the stress plate plus sleeve combination.
```

### 01:00:30,360–01:02:17,360

```text
Okay, so the second step is very high. Can you explain? The value is very high compared with the 1200.  Yes. We see, yeah, there's really a very high value of 2670 Newton.  This is, but in general, this is the result of the FM tests.  In this process, it's a conversion calculation from the FM rating and the layout and the pattern of the fastening system to the characteristic FM value.  And yeah, in general, that's the process. That's the defined process behind it.  So we see very high values. That's the result on the FM test on ISOVALT.  It seems the test procedure, which is different than the ETA test procedure, fits very good to any field fastening system.  But we are not in danger because this is only one value and there is always the pull-out values from roof calculator is in the background.  So if this is a very high value, probably the pull-out value will be the value which limits the fastening afterwards.  So this is a safe way also to calculate.
```

### 01:02:17,360–01:03:57,360

```text
Yeah. And additionally, we are calculating with the pre-requirements, with the setup we showed you before in the theory.  So we have the safety factors. We have this wind speed map from FM, which has, I can tell you, really high wind loads or wind speeds.  And so we are fine with that. Okay. I close this. We are now prepared for a calculation according to FM.  So we start a new calculation and we calculate now exactly our project, our project that [redacted] showed us before.  Okay. So how we do the calculation? I briefly go through it.  First of all, in the country, I choose FM global. That's important.  Then I have another option to choose the country or I have to choose the country.  In this case, so it's France. We have a project in Paris.  Project or example project we call it.  Then the side city is Paris.
```

### 01:03:57,360–01:05:14,360

```text
Okay. Okay. The terrain category. This was predefined with 3.  Then we look in the wind speed map.  And you see here the wind speed map of, yeah, according to FM.  And this is, you see, there are some countries like, for example, in Hungary, there is not really a definition.  No, no. There is no definition of the wind speed.  So there you have the possibility to take the wind speed from the national annex of the Eurocode 1.  Okay. But we keep on our project.  This means we have to, we are searching for the wind speed in Paris.  And this is, you see, the 27 meter per second goes through Paris.  So I close this and I choose here 27 meter per second.
```

### 01:05:14,360–01:06:04,360

```text
The side altitude, this is filled in automatically when I write down here the side city Paris.  I go to next step.  Then we come to the building height with it, which is 15.7.  Then we have a flat roof.  We have a normal flat roof.  Let's say we have no parapets.  Then we go to the roof editor.  And here we fill in the roof size, which is 26.  It's quite small here.  26 or the, the, the roof is not small, but you, the, the letters here are quite small.
```

### 01:06:04,360–01:06:59,360

```text
So 26 by 54 meter.  I draw this, the roof and I save it.  And now you see the shape of the roof with the correct parameter and corner zones.  Field zone, parameter, corner.  Good.  Then we choose the deck.  This was a concrete deck.  We define this concrete deck when this is not a prefabricated concrete, but it's a mass concrete.  So there is no inner pressure in this case.  The main construction, so the, the safety coefficient is 1.5.
```

### 01:06:59,360–01:07:46,360

```text
We leave this.  We go to next step.  And here we define the insulation and the fixing of the insulation.  Let's say there is no additional fixing for the mineral insulation boards.  Here we define the insulation.  This is mineral wool with 180 millimeter.  Insert this.  And now we come to the fastening system.  And I do not need the optimizer because we do, we have just one membrane width and one membrane  type available.
```

### 01:07:46,360–01:08:40,360

```text
And it's just one necessary.  So we define same for all zones.  This is a Cica.  And now you see the Cica plane G with two meter widths.  The, the stress plate or the, comes from.  Do only FM membranes come now?  Yes.  You see here, here only membranes are visible where FM characteristic values are already defined.  And therefore you see, you see just three of these.  At this membrane, we have just defined the correct characteristic pull through value.
```

### 01:08:40,360–01:09:32,360

```text
Okay.  Then we come to the stress plate or sleeve system.  So this is from us.  And it's the, yeah, the ISO belt system sleeve system.  We select the fasteners also from us.  And we go for the TIT25, which is already in the FM assembly and approval.  Okay.  Next thing is to go for a free field fixing.  And we select, it's a, it should be a square pattern, square layout of the fastening system.  We insert these values.
```

### 01:09:36,360–01:10:45,360

```text
Good.  And then we go to next step.  And then you have finished your first FM calculation in the roof calculator.  You see here, if we look at the results, it's the W total.  So this is the total wind uplift force in the corner parameter field zone.  You see the membrane, you see the fastening system, the fastener.  And now you also see the design value, the correct design value, which in this case is 915 Newton.  And this value comes from, this is the limiting value of the pull out of the TI fastener.  We need 4.44 fasteners per square meter.  The fastener distance is 474 millimeter by 476.
```

### 01:10:45,360–01:12:01,360

```text
So it's, yeah, it's a square pattern.  In the corner here with 530 by 532 in the parameter and in the field 685 millimeter.  Yeah, we save this data.  We can also save the result here for the calculation for the PDF.  We can open the PDF.  Again, we click here, we open directly.  And now you see this calculation, which is according to FM Global.  It's, yeah, you know, it's a mixture.  It's also according, some parts are from Eurocode, others are from FM.  It's a combination calculation.
```

### 01:12:01,360–01:13:03,360

```text
Again, we did not consider the pattern, the layout from FM.  Because that's the FM approach, accepted approach again.  So this is accepted and we do not consider that.  We transfer it into our calculation.  Yes, and here you see the roof drawing with the field parameter corner zone with the measurements in.  Surely, where is the security factor 2.0?  Yes, that's a good question.  So we learned before that the minimum safety factor for FM calculations is 2.0.  How do we handle this?  We have two, let's say, two influences.
```

### 01:13:03,360–01:14:29,360

```text
The first influence is the safety factor on the load side.  And this you see, you see here, the safety factor on the load side is 1.5.  That's on the wind load side.  And the other safety factor on the component side, on our fasteners and on the fastening system is also 1.5.  Which is for the pull-through value between the membrane and the fastening and the stress blade, in this case.  And it's quite easy.  So if we multiply now the safety factor γq on the wind load with the safety factor γm on the component side,  also 1.5, we get a result of 2.25.  And so the total safety factor in this case is 2.25.  And the requirement is a minimum of 2.0.
```

### 01:14:29,360–01:16:07,360

```text
This means we fulfill the required total safety factor of 2.0.  For this I can show you one, it's quite easy, if we go to about, then we can see here the standard, the γm value for the component side.  We open this document and you see right, the first table is for fm global.  Maybe it looks a little bit complicated, but in general this is the γm here between membrane and stress blade or sleeve.  With 1.5, I just explained this.  And this is the load side also with 1.5.  So we get a total safety factor of 2.25.  So we fulfill, over fulfill more or less a little bit, the criteria of fm.  So this is why there is the safety factor of 2 considered.  There is another question from [redacted].
```

### 01:16:07,360–01:17:43,360

```text
What is the fm rating of the calculation we did?  The fm rating?  You know, we converted the fm rating.  We consider the fm rating when we get the sign value out in the root calculator.  We see here the overview of this fm assembly, and this includes also the wind uplift rating according fm.  And this is, in this case, 75 psi.  And, yeah, that's the rating for this fastening system with exactly this fastening pattern of 24 by 48 inch.  And, we convert this fm rating into a design value in the roof calculator.  And, yeah, that's the process behind.  So, yeah, we have a rating, which means, yeah, this is a pressure, a negative wind pressure.
```

### 01:17:43,360–01:19:51,360

```text
And, we have a pattern.  And, out of these three data, we can exactly calculate a corresponding or a resulting design characteristic value.  And, that's what we do.  So, I have another very important information.  So, we have now showed you exactly the total process, how to calculate an fm project in Europe.  So, the reason behind is that this characteristic value here in the database, this can change depending on the fm rating.  So, when we, again, we have calculated before with the design or with the characteristic value of 2670, which was the basis for this characteristic value was before the fm assembly in the roof.  So, when you have another project on, I don't know, on steel deck, you have to search for the assembly first, then you have to define the correct, the correct, here, you have to define a new characteristic value.  And, then you have to take this new value and put it into the roof, put it into the roof calculator.  So, this data, this will change from project to project.
```

### 01:19:51,360–01:21:06,360

```text
So, be aware and really change this and adapt this data on every calculation you make.  That's important.  And you saw it, it's very fast done.  So, but this way you really have a very correct calculation.  George, do we have a written statement from fm saying that this process is accepted by them in Europe?  We have a written statement that adaptions have to be done.  You know, it's not easy because if you do this process, probably not every fm engineer can follow you.  And you know better what is the fact than the fm engineer.  One point I have written is also, we need a little bit more experience in this process.  I think this is much better than everything we did in the past.
```

### 01:21:06,360–01:22:11,360

```text
And probably this is much, much better than our competitor, they do anyway.  And we take a kind of leading role in this approach.  But we, we have, we have some, some backgrounds, also writings here, but this is not an official statement.  You know, you will never in 100 years probably get an official statement from FM USA to this approach.  They have no clue about the European circumstances and things.  And this is also where FM Europe often struggles a little bit.  They do not get the agreement.  But yes, we have, we have emails, we have a written statement here that adaptions needs to be done.  But not in every point in this, this approach.  There we need a little bit more experience.
```

### 01:22:11,360–01:23:30,360

```text
Maybe, maybe we can get something like that.  We will try for sure, convince also the FM European responsible people.  But let's start doing this process and collect all the experience and then discuss it in the group again.  So, in general, if you have, so we have showed you now two examples with ISOWELT, more or not more or less.  And in detail, it's exactly the same process with, with seam fixing.  So, if you have an ISOFAST system with IR2, if you have an ISOTAC system with the RP48 sleeves, what else?  You can do exactly the same.  Of course, the, yeah, the FM approvals in general for ISOWELT, they are now brand new.  And they are quite accessible.  We have a lot of membranes included there.
```

### 01:23:30,360–01:24:32,360

```text
And really a very, very, very good and a lot of approvals.  But of course, you can do the same process with seam fixing with our ISOTAC and our ISOFAST system.  You get also, yeah, it's exactly the same.  At the end, you do not calculate a field fastening system, but a seam fastening system.  Okay, yes, no, no, no.  My proposal is that, that everyone now really tries to play around a little bit with the, with the roof now, for example.  You can also try to put in insulation.  We did not try everything there.  We could do that as well.  Try to put in insulation.
```

### 01:24:32,360–01:25:33,360

```text
There is always a little bit of danger.  You get no results anymore if you make it too narrow the whole approach.  But, however, try it.  You're, you're very fast.  Anyway, in RUVNAV and you get results.  Now we showed how to implement it into the roof calculator as well.  Make a, make a finished FM calculation.  Yeah, we are already at, at the end.  So the point is now really, if there are, if there are questions and we propose that you bring the questions into the chat because it's, it's not possible with so much participants that everyone speaks here.  And we have a next question here from [redacted].
```

### 01:25:33,360–01:27:03,360

```text
Is it not quicker, I think everyone can read it, but okay.  Is it not quicker for us in the M mode to use RUVNAV for the calculation and rating, which is understood by local FM engineers?  Yeah, we, [name], maybe we can discuss this once, but the problem again will be that, that if you do that, how, how do you handle the pattern, which is not possible very often with the European steel deck?  How do we handle with the different pullout values in our steel deck than in the high strength steel deck from, from USA?  But if you have local, the better approach with, with using RUVNAV also for calculations.  And we saw that you did that in, in the past, you can also continue with that, uh, in your ammo.  So, we, we think it's a really, um, good, um, good approach to use our software we have with the ratings, with the, with the design values of, of FM.  So, we make, uh, uh, uh, a mix of, of both.  We take out the best of both words.  And we already saw this is, many times, it's accepted from the FM engineers.
```

### 01:27:03,360–01:28:17,360

```text
So, this is really, uh, FM accepted, so to say.  Okay.  Other, other, other questions.  I mean, of course, we support you.  We support you, we support you, we support you, we support you, we support you, of course, best possible in, in any, uh, case, in, in, for questions and so on.  What we, let's say, what we, uh, expect now is that you, uh, that you make your experience with, uh, the RUVNAV search,  with, uh, with, uh, the editing or, with, to edit or to add the, uh, correct, uh, values in the RUVNAV calculator.  I think this is now shown in detail.  You can watch the video afterwards.  We, we make a video out of this training.
```

### 01:28:17,360–01:29:22,360

```text
And, um, I think this should, shouldn't be a problem.  Uh, and for all, or for, definitely for all questions, we are, yeah, we are here.  Please contact us and then we support you as best as we can and as best as we know.  Hmm.  Okay.  So, this, the video of this training and all the documents related, we will make available for everyone, for you, uh, in the internet.  Probably you can also, if you follow afterwards, the link, um, of the invitation and so on.  There are also the documents, uh, I think here are documents, um, also in this, in this training.  And the video will be added after the finish of the training as well.  So, we have probably, it will, there will be an effort info about this also.
```

### 01:29:22,360–01:30:43,360

```text
So, I see there are, uh, uh, there's another question from [name] and just see.  Does the program calculate in other way or the only changes are the wind map and characteristic value?  Okay, [name], uh, yes, as we, as we heard before, it's a mixture of FM requirements and, uh, Eurocode 1 requirements.  So, in, in general, we have seen before what we, what are the, what is the setup, uh, of the FM calculations in the roof calculator.  And this is the, the safety factors.  They are different to, to our Eurocode approach to.  And this is the, the values which are based on FM ratings, the pull-through values in this case.  Um, this is the wind speed.  Yeah, yeah.  Yes, and that's, that's it more or less.
```

### 01:30:43,360–01:31:24,360

```text
But the calculation is the same because there are physical rules behind, uh, these, these, these calculations.  So, the way to calculate is the same afterwards.  Yes, there is a wind uplift and there is a resulting, uh, force or, or value for the fastening, fastening system.  And, yeah, and we get the result of the required fasteners per square meter.  The concept behind is the same, but with different requirements, yeah.  Yeah.  Is this clear?  Yeah.  Okay.  Okay.
```

### 01:31:24,360–01:32:07,360

```text
We are finished.  We do not see any more questions.  For sure, questions will arise and, and, and maybe it's easier than to discuss this one-to-one.  So, thank you everyone for participating.  I think it was a real success.  We have many participants.  We had some work to prepare all this, but, uh, we are convinced, we are convinced it's worth  to do.  And, so, let's, let's try it.  Let's experience this and then share again the experience and learn from each other.
```

### 01:32:07,360–01:34:19,340

```text
So, we wish you a nice rest of the day and all the best.  Good pride from our side.  Goodbye together.  Bye-bye.  Goodbye together.  Bye-bye.  Bye-bye.  Bye-bye.  Bye-bye.  Bye-bye.
```
