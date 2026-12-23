# DECISIONS

## a. How does your code choose between competing duties?

so the function name is best_plan its in planner/core.py file . it basically checks every proposed duty for legality first via duty_leaglity and then considers every combination of 0,1 or 2 legal duites that does not share a leg. it socres each combintaion by the most legs covered first and then fewest crews and then least waitign time and after that it picks best scoring one
it checks each valid combination and does not take a shortcut. ther is no combiantion that can go missing the best one which we find is actual best not a false best
it only checks pair because there are only 2 crews if crew count was much larger checkign each combination will be slow . like for 12 duites and 6 crews its 924 combintaion so this is a cost tradeoff not a coreccetness bug

## b. A worked example of your own

we have leg L1 A -> B, it departs 0 and arrives 20
then , L2 B -> C, Arrives 48
Duty D1 = L1 then L2 as one crew fly both , D2 = L1 only , D3=L2 only
now before L2 departs 36 , gap is 16 which is greater than 15 which us legal D1 wins as for this one crew does instaed on 2 needed

now we change L2 depart 36 to 26 now gap is 6 which is illegal as gap should be equal or more than 15 so D1 break we fall back to D2 and D3

## c. A design choice you considered, and one you set aside

we made brute force which check each and every combintaion
we could have considered grredy by picking whichever duty cinvers most legs first then filling second crew with whatvere's left
why we set it as greedy because it get stuck it can grab a duty that can block two other duites which together would have convered more legs than one big duty alone
The test that catches this is test_longest_duty_first_would_lose_coverage which is in tests/test_planner.py file. it sets up a duty Big that is 2 legs that overlaps both of two smaller duties "A" which is 1 leg and "B" which is 2 legs. a greedy longest-first approach would pick Big and get stuck at 2 legs covered, while A+B together legally cover 3 legs. If someone swapped best_plan's brute force for a greedy heuristic, this test would fail.
