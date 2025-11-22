AGENCIES = [
    # { "id": "pingpugs", "name": "PingPugs", "url": "http://pingpugs.com/" },
    # { "id": "partypassport", "name": "Party Passport", "url": "https://partypassport.travel/" },
    # { "id": "zostel", "name": "Zostel", "url": "https://www.zostel.com/" },
    { "id": "captureatrip", "name": "Capture A Trip", "url": "https://www.captureatrip.com/" },
    { "id": "rambleroamers", "name": "Ramble Roamers", "url": "https://rambleroamers.com/" },
    { "id": "go4explore", "name": "Go4Explore", "url": "https://go4explore.com/" },
    # { "id": "tripoto", "name": "Tripoto", "url": "https://www.tripoto.com/" },
    # { "id": "traveltriangle", "name": "Travel Triangle", "url": "https://traveltriangle.com/" },
    # { "id": "thrillophilia", "name": "Thrillophilia", "url": "https://www.thrillophilia.com/" },
    # { "id": "bookoftrips", "name": "Book of Trips", "url": "https://www.bookoftrips.in/" },
    # { "id": "justwravel", "name": "JustWravel", "url": "https://www.justwravel.com/" },
    # { "id": "thetravelstory", "name": "The Travel Story", "url": "https://thetravelstory.net/" },
    # { "id": "metanoia", "name": "Metanoia Expeditions", "url": "https://www.metanoiaexpeditions.com/" },
    { "id": "deshvidesh", "name": "Desh Videsh Travels", "url": "https://www.deshvideshtravels.com/" },
    # { "id": "wanderon", "name": "WanderOn", "url": "https://wanderon.in/" },
    # { "id": "tripver", "name": "Tripver", "url": "https://tripver.com/" },
    # { "id": "journeyrouters", "name": "Journey Routers", "url": "https://www.journeyrouters.com/" },
    # { "id": "holidaytribe", "name": "Holiday Tribe", "url": "https://www.holidaytribe.com/" },
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0 Safari/537.36"
}

REQUEST_TIMEOUT = 12  # seconds
MAX_PACKAGE_PAGES_PER_SITE = 40  # to avoid runaway scraping
SLEEP_BETWEEN_REQUESTS = 1.0  # polite delay

# Heuristics for link discovery
PACKAGE_KEYWORDS = [
    "trip", "package", "tour", "itinerary", "book", "booking", "trips", "vacation", "holiday", "experience"
]

CURRENCY_SYMBOLS = {
    "₹": "INR", "Rs": "INR", "INR": "INR", "Rs.": "INR",
    "$": "USD", "USD": "USD",
    "€": "EUR", "EUR": "EUR",
    "£": "GBP", "GBP": "GBP",
    "AUD": "AUD", "CAD": "CAD",
}

MONTHS = {
    "jan":1,"january":1,"feb":2,"february":2,"mar":3,"march":3,"apr":4,"april":4,"may":5,"jun":6,"june":6,
    "jul":7,"july":7,"aug":8,"august":8,"sep":9,"sept":9,"september":9,"oct":10,"october":10,"nov":11,"november":11,"dec":12,"december":12
}