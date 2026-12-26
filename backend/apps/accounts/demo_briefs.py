"""A brief for each topic of the demo's two branches: the problem, three objectives and the scope."""

BRIEFS = {
    "Campus Event Recommendation System": (
        "Notices of campus events reach few students, and attendance at workshops is low. The system recommends events "
        "by branch, Year and interests.",
        (
            "Publish events with date, venue and audience",
            "Recommend events from a student's profile and past attendance",
            "Send reminders and record attendance",
        ),
        "Events of one campus; ticket sales are excluded.",
    ),
    "Online Exam Proctoring with Face Tracking": (
        "One invigilator cannot supervise every candidate in an online examination. The system tracks the face and "
        "gaze of each candidate and flags suspicious intervals for review.",
        (
            "Verify the identity of the candidate before the examination",
            "Detect absence, a second face and repeated off-screen gaze",
            "Provide the invigilator with a time-stamped list of flagged intervals",
        ),
        "Webcam-based examinations on laptops; the final decision remains with the invigilator.",
    ),
    "Library Seat Booking Portal": (
        "Library seats are fully occupied before examinations, and availability cannot be checked in advance. The "
        "portal displays free seats by hall and accepts bookings by the hour.",
        (
            "Display the availability of seats in each hall",
            "Book, extend and cancel a seat from a phone",
            "Release a booked seat that is not occupied within 15 minutes",
        ),
        "Reading halls of the central library.",
    ),
    "Secure File Sharing with Blockchain": (
        "Question papers and other confidential files are exchanged by e-mail without a record of access or changes. "
        "The system stores encrypted files and writes every access to a blockchain ledger.",
        (
            "Encrypt files before upload and share them with named recipients",
            "Record every upload, view and change in a tamper-evident ledger",
            "Verify the integrity of a file against the ledger",
        ),
        "Documents exchanged between departments; public sharing is excluded.",
    ),
    "Plagiarism Checker for Source Code": (
        "Text comparison misses copied programs in which names and layout were changed. The checker compares the "
        "syntax trees of submitted programs and reports structural similarity.",
        (
            "Parse Java and Python programs into normalised syntax trees",
            "Compute a similarity score for each pair of submissions",
            "Display matching regions side by side",
        ),
        "Laboratory submissions of one class; internet sources are excluded.",
    ),
    "Smart Timetable Generator": (
        "Manual preparation of the department timetable takes several days, and each change creates new clashes. The "
        "generator produces a clash-free timetable with a genetic algorithm.",
        (
            "Model teachers, rooms, Sections and laboratory hours as constraints",
            "Generate a timetable without clashes",
            "Repair the timetable after a change with a minimum of moves",
        ),
        "One department; examination timetables are excluded.",
    ),
    "Crowd Density Estimation from CCTV": (
        "Crowding at the gates during college festivals is detected late. The system estimates crowd density from CCTV "
        "images and alerts security staff above a set limit.",
        (
            "Train a density estimation model on public crowd data",
            "Estimate the number of persons in each camera view",
            "Alert security staff when the limit is exceeded",
        ),
        "Four fixed cameras at the main gates; identification of persons is excluded.",
    ),
    "Phishing URL Detection": (
        "Fraudulent links that imitate bank and college websites lead to stolen accounts. The system classifies a link "
        "as safe or suspicious before the page opens.",
        (
            "Extract lexical and domain features from links",
            "Train and compare three classifiers on public data sets",
            "Provide a browser extension with a warning before the page opens",
        ),
        "Web links; e-mail attachments are excluded.",
    ),
    "Voice-Based Email for the Visually Impaired": (
        "Standard e-mail programs depend on the screen and are difficult to use without sight. The application "
        "provides reading, writing and sending of e-mail by voice.",
        (
            "Convert spoken commands to e-mail actions",
            "Read messages aloud in English",
            "Confirm recipient and content by voice before sending",
        ),
        "IMAP accounts; attachments are excluded.",
    ),
    "College Bus Tracking App": (
        "The position and delay of college buses are not known at the stops. The application displays the live "
        "position of each bus and the expected arrival time.",
        (
            "Transmit the bus position from the driver's phone",
            "Estimate the arrival time at each stop",
            "Notify students of delays and route changes",
        ),
        "College bus routes; ticketing is excluded.",
    ),
    "Expense Splitter for Hostel Rooms": (
        "Shared expenses in hostel rooms are recorded informally and lead to disputes. The application records each "
        "expense, divides it among the members and displays the balance of each member.",
        (
            "Record expenses with payer, amount and participants",
            "Compute balances with a minimum of repayments",
            "Produce a monthly statement for each room",
        ),
        "Groups of up to ten members; payment processing is excluded.",
    ),
    "Peer-to-Peer Tutoring Platform": (
        "Students who need support in a subject have no directory of senior students willing to teach. The platform "
        "matches learners and tutors by subject and free hours.",
        (
            "Register tutors with subjects and available hours",
            "Match requests to tutors and confirm sessions",
            "Collect feedback after each session",
        ),
        "Students of one college; paid tutoring is excluded.",
    ),
    "Medicine Reminder Mobile App": (
        "Elderly patients with several medicines miss doses or take incorrect ones. The application issues reminders "
        "by schedule and informs a family member of a missed dose.",
        (
            "Store medicines with dose, time and duration",
            "Issue reminders without internet access",
            "Notify a family member when a dose is not confirmed",
        ),
        "Android phones; medical advice is excluded.",
    ),
    "Lost and Found Portal for Campus": (
        "Lost articles are kept in several offices without a common register. The portal lists found articles with "
        "photographs and manages claims by the owners.",
        (
            "Register found articles with photograph, place and date",
            "Match lost reports with found articles by category and description",
            "Record the identity of the claimant on return",
        ),
        "Articles found on one campus.",
    ),
    "Code Review Bot for GitHub Projects": (
        "Student teams often merge code without review. The bot examines each pull request and comments on defects and "
        "style violations.",
        (
            "Run static analysis on every pull request",
            "Post comments at the affected lines",
            "Report the review status to the repository owner",
        ),
        "Python and JavaScript repositories on GitHub.",
    ),
    "Real-Time Chat with End-to-End Encryption": (
        "Operators of common chat services can read messages stored on their servers. The application encrypts "
        "messages on the sender's device and decrypts them only on the recipient's device.",
        (
            "Exchange keys between devices with the Signal protocol",
            "Deliver messages in real time with delivery status",
            "Store only encrypted content on the server",
        ),
        "Text and images between two persons; group calls are excluded.",
    ),
    "Blood Donor Finder": (
        "In an emergency, relatives search for donors by telephone. The application lists willing donors by blood "
        "group, distance and date of last donation.",
        (
            "Register donors with blood group, location and last donation",
            "Search eligible donors within a chosen distance",
            "Send a request without disclosing the phone number of the donor",
        ),
        "One district; blood bank stock is excluded.",
    ),
    "Parking Slot Availability Web App": (
        "Staff and visitors search the campus for free parking spaces at peak hours. The application displays the "
        "number of free spaces in each parking area.",
        (
            "Record entries and exits at each parking area",
            "Display free spaces by area on a map",
            "Report peak hours to the administration",
        ),
        "Four campus parking areas; payment is excluded.",
    ),
    "Food Waste Tracker for Canteens": (
        "Canteens plan quantities by estimate and discard the surplus. The application records daily leftovers and "
        "forecasts the quantity for the next day.",
        (
            "Record quantities cooked and left for each dish",
            "Forecast demand from weekday, menu and calendar",
            "Report weekly waste by dish",
        ),
        "Two campus canteens.",
    ),
    "Railway Ticket Fraud Detection": (
        "Agents book large numbers of tickets under false identities and resell them. The system detects such booking "
        "patterns for investigation.",
        (
            "Derive features from booking time, device and passenger names",
            "Train an anomaly detection model on synthetic booking data",
            "Rank suspicious accounts for investigation",
        ),
        "Synthetic and published data; access to the live reservation system is excluded.",
    ),
    "Sign Language to Text Translator": (
        "Communication between deaf students and teachers depends on an interpreter. The system recognises signs from "
        "a camera image and displays them as text.",
        (
            "Collect a data set of common classroom signs",
            "Recognise signs from hand landmarks in real time",
            "Display the recognised words as text",
        ),
        "Fifty signs of Indian Sign Language; continuous sentences are excluded.",
    ),
    "Personal Finance Dashboard": (
        "Students keep no record of expenses and exceed their monthly budget. The dashboard classifies expenses and "
        "compares them with the budget.",
        (
            "Import expenses from bank messages and manual entries",
            "Classify expenses by category",
            "Compare spending with the monthly budget",
        ),
        "Personal use; investment advice is excluded.",
    ),
    "Alumni Networking Portal": (
        "The college has no common directory of former students. The portal connects final-year students with alumni "
        "by company, role and field.",
        (
            "Maintain verified alumni profiles",
            "Search alumni by company, role and location",
            "Manage requests for guidance and referrals",
        ),
        "Alumni of one college; job applications are excluded.",
    ),
    "Online Voting System with OTP": (
        "Student elections on paper occupy a full day, and counting errors lead to objections. The system "
        "authenticates each voter by one-time password and counts the votes automatically.",
        (
            "Authenticate voters by college record and one-time password",
            "Ensure one vote per voter and separate identity from vote",
            "Publish results with an audit record",
        ),
        "Student council elections; public elections are excluded.",
    ),
    "Disaster Alert Broadcast System": (
        "Cyclone warnings reach coastal villages with delay. The system distributes one official warning by text "
        "message, voice call and siren at the same time.",
        (
            "Receive warnings from the meteorological feed",
            "Distribute them by message, voice call and siren",
            "Record delivery for each village",
        ),
        "Cyclone and flood warnings for one coastal district.",
    ),
    "Smart Inventory for Small Shops": (
        "Small shops detect missing stock only on a customer's request. The system records sales and purchases and "
        "recommends orders before the stock is exhausted.",
        (
            "Record sales and purchases by barcode",
            "Forecast the date on which each item runs out",
            "Recommend orders by supplier",
        ),
        "Shops with up to 1,000 items; accounting is excluded.",
    ),
    "Smart Street Light Controller": (
        "Street lights operate at full power on empty roads. The controller dims the lamps at low traffic and restores "
        "full brightness on detection of movement.",
        (
            "Detect vehicles and pedestrians with infrared sensors",
            "Control lamp brightness by pulse-width modulation",
            "Measure the energy saved against fixed operation",
        ),
        "Ten lamps on one campus road.",
    ),
    "Solar Charge Monitor": (
        "Dust and loose connections reduce the output of solar panels without notice. The device compares the output "
        "with solar irradiance and reports a loss.",
        (
            "Measure voltage, current, temperature and irradiance",
            "Compute the expected output and the deviation",
            "Report faults on a mobile dashboard",
        ),
        "Rooftop systems up to 5 kW.",
    ),
    "RFID Library Gate": (
        "Books leave the library without issue. The gate reads the tag of each book and raises an alarm for books that "
        "are not issued.",
        (
            "Read several tags at the gate at the same time",
            "Check the issue status in the library database",
            "Raise an alarm and record the event",
        ),
        "One exit gate; self-service issue is excluded.",
    ),
    "Water Tank Level Alert": (
        "Hostel water tanks overflow or run dry because levels are checked by hand. The device measures the level and "
        "operates the pump automatically.",
        (
            "Measure the water level with an ultrasonic sensor",
            "Switch the pump at set limits with dry-run protection",
            "Report level and pump status to a phone",
        ),
        "Two overhead tanks and one sump.",
    ),
    "Gesture Controlled Wheelchair": (
        "Persons with limited arm strength cannot operate a manual wheelchair or a joystick. The wheelchair is "
        "controlled by small movements of the hand.",
        (
            "Recognise five hand gestures with an accelerometer",
            "Control direction and speed of two motors",
            "Stop automatically at obstacles and on loss of signal",
        ),
        "Indoor use on level floors.",
    ),
    "IoT Weather Station": (
        "District forecasts do not reflect the weather of individual fields. The station measures local conditions and "
        "publishes them for farmers.",
        (
            "Measure temperature, humidity, rainfall and wind",
            "Transmit readings by LoRa to a gateway",
            "Display daily and seasonal records",
        ),
        "Three stations in one village; forecasting is excluded.",
    ),
    "Vehicle Accident Alert": (
        "Assistance after road accidents is delayed when no report is made. The device detects an impact and sends the "
        "location to the family and the ambulance service.",
        (
            "Detect an impact from acceleration and tilt",
            "Send the GPS location by GSM within 30 seconds",
            "Allow the driver to cancel a false alarm",
        ),
        "Two-wheelers and cars within GSM coverage.",
    ),
    "Heart Rate Monitor Band": (
        "Irregular heart rates remain undetected between medical check-ups. The band measures the pulse continuously "
        "and issues an alert for abnormal values.",
        (
            "Measure the heart rate with an optical sensor",
            "Remove motion artefacts from the signal",
            "Alert the wearer and store the record on a phone",
        ),
        "Heart rate monitoring; diagnosis is excluded.",
    ),
    "Smart Parking Sensor": (
        "Drivers search for free spaces row by row. A sensor in each space reports occupancy to a display at the "
        "entrance.",
        (
            "Detect a vehicle with a magnetic and an ultrasonic sensor",
            "Transmit the status over a low-power network",
            "Display the number of free spaces at the entrance",
        ),
        "Twenty spaces of one parking area.",
    ),
    "Home Automation Hub": (
        "Smart devices of different manufacturers need separate applications. The hub controls lights, fans and locks "
        "through one interface.",
        (
            "Connect Wi-Fi, Zigbee and Bluetooth devices",
            "Control devices from one application",
            "Run schedules and rules without internet access",
        ),
        "Lights, fans and locks in one home.",
    ),
    "Wireless Notice Board": (
        "Printed notices are changed by hand in every block. The boards display notices sent from the office over the "
        "campus network.",
        (
            "Publish notices from a web page",
            "Update all displays over Wi-Fi",
            "Display urgent notices immediately",
        ),
        "Text notices on six displays.",
    ),
    "Fire Detection Robot": (
        "Firefighters enter smoke-filled rooms without information on the location of the fire. The robot enters "
        "first, locates the fire and transmits images.",
        (
            "Detect flame, smoke and temperature",
            "Navigate a room and avoid obstacles",
            "Transmit video and the location of the fire",
        ),
        "Indoor rooms on one floor; extinguishing is excluded.",
    ),
    "Smart Helmet for Two-Wheelers": (
        "Many riders do not wear or fasten the helmet. The ignition is enabled only when the helmet is worn and "
        "fastened.",
        (
            "Detect wearing and fastening of the helmet",
            "Enable the ignition through a wireless link",
            "Detect alcohol in the breath of the rider",
        ),
        "Two-wheelers with electric ignition.",
    ),
    "Li-Fi Data Transfer Prototype": (
        "Radio transmission is restricted near sensitive hospital equipment. The prototype transmits data through "
        "visible light from an LED lamp.",
        (
            "Modulate an LED lamp without visible flicker",
            "Receive the data with a photodiode circuit",
            "Measure data rate and error rate against distance",
        ),
        "One-way transmission over two metres.",
    ),
    "Soil Moisture Based Irrigation": (
        "Irrigation by fixed schedule wastes water when the soil is still moist. The system operates the pump "
        "according to soil moisture at root depth.",
        (
            "Measure soil moisture at two depths",
            "Operate the pump between set limits for each crop",
            "Compare water use with scheduled irrigation",
        ),
        "Drip irrigation of a quarter-acre plot.",
    ),
    "Bluetooth Controlled Robot Car": (
        "Narrow drains and pipes cannot be inspected by a person. The vehicle carries a camera and is controlled from "
        "a phone.",
        (
            "Build a four-wheel vehicle for pipes from 30 cm diameter",
            "Control movement and lighting by Bluetooth",
            "Transmit video and store images of defects",
        ),
        "Dry pipes up to 20 metres.",
    ),
    "Air Quality Monitor": (
        "The nearest official monitoring station does not represent the air in classrooms. The device measures "
        "pollutants indoors and recommends ventilation.",
        (
            "Measure particulate matter, carbon dioxide and humidity",
            "Calibrate the sensors against a reference instrument",
            "Display the air quality index of each room",
        ),
        "Six classrooms for one semester.",
    ),
    "Smart Dustbin with Level Sensing": (
        "Waste is collected by fixed schedule, although bins fill at different rates. Each bin reports its level, and "
        "the collection route follows the need.",
        (
            "Measure the fill level with an ultrasonic sensor",
            "Transmit levels by LoRa to a central dashboard",
            "Propose a daily collection route",
        ),
        "Twenty bins on one campus.",
    ),
    "Railway Track Crack Detector": (
        "Manual inspection of railway track can miss fine cracks. A trolley moves along the rail, detects cracks and "
        "transmits their location.",
        (
            "Detect surface cracks with ultrasonic and infrared sensors",
            "Record the GPS location of each defect",
            "Transmit the report to the control room",
        ),
        "Surface cracks on a test track.",
    ),
    "Patient Health Monitor over IoT": (
        "Vital signs in general wards are measured only a few times a day. The device records pulse, oxygen saturation "
        "and temperature continuously and alerts the nurse.",
        (
            "Measure pulse, oxygen saturation and temperature",
            "Transmit readings to a ward dashboard",
            "Alert the nurse when a limit is exceeded",
        ),
        "Eight beds in one ward; diagnosis is excluded.",
    ),
    "Voice Controlled Home Lights": (
        "Wall switches are out of reach for persons with limited mobility. The system controls lights and fans by "
        "spoken commands in Telugu and English.",
        (
            "Recognise twelve commands without internet access",
            "Control four appliances through relays",
            "Reject commands below a confidence limit",
        ),
        "One room with four appliances.",
    ),
    "Anti-Theft Vehicle Tracker": (
        "Stolen motorcycles are rarely recovered. A concealed device reports the location and allows the owner to "
        "disable the engine.",
        (
            "Detect movement without the owner's key",
            "Report the GPS location by GSM",
            "Disable the ignition at standstill on command",
        ),
        "Motorcycles within GSM coverage.",
    ),
    "Smart Energy Meter": (
        "Households learn their electricity consumption only from the monthly bill. The meter displays daily "
        "consumption and warns before the next tariff slab.",
        (
            "Measure energy with an accuracy of two per cent",
            "Display consumption by day and appliance group",
            "Warn before the next tariff slab",
        ),
        "Single-phase domestic connections.",
    ),
    "Automatic Plant Watering Unit": (
        "Potted plants in offices dry out during holidays. The unit waters each pot according to the moisture of its "
        "soil.",
        (
            "Measure soil moisture in each pot",
            "Supply water through separate valves",
            "Warn when the water tank is empty",
        ),
        "Eight indoor pots.",
    ),
    "Obstacle Avoiding Delivery Bot": (
        "Files and parcels are carried between campus blocks by hand. The robot transports them along corridors and "
        "avoids obstacles.",
        (
            "Follow a stored route along corridors",
            "Detect and avoid persons and objects",
            "Release the compartment to the recipient by code",
        ),
        "Loads up to 5 kg on one floor.",
    ),
    "Drowsiness Alert for Drivers": (
        "Drowsiness is a frequent cause of accidents on night routes. A camera monitors the eyes of the driver and "
        "activates an alarm on signs of drowsiness.",
        (
            "Measure eye closure and yawning from video",
            "Operate under infrared light at night",
            "Activate an alarm within two seconds",
        ),
        "Bus and lorry drivers; control of the vehicle is excluded.",
    ),
    "Digital Door Lock with Keypad": (
        "Laboratory keys are copied or lost. The lock opens by an individual code and records each entry.",
        (
            "Assign a code and validity period to each user",
            "Record entry time and user",
            "Operate on battery during a power failure",
        ),
        "Four laboratory doors.",
    ),
    "Earthquake Early Warning Sensor": (
        "The first weak waves of an earthquake precede the destructive waves by seconds. The device detects them and "
        "activates an alarm.",
        (
            "Detect primary waves with an accelerometer",
            "Distinguish them from traffic and footsteps",
            "Compare three devices before an alarm",
        ),
        "Local warning for one building; prediction is excluded.",
    ),
    "Smart Shopping Trolley": (
        "Billing at the counter causes queues in supermarkets. The trolley registers each item on insertion and "
        "displays the total.",
        (
            "Read items by barcode and check them by weight",
            "Display items, prices and total",
            "Transfer the bill to the counter for payment",
        ),
        "One supermarket; payment at the trolley is excluded.",
    ),
    "Gas Leakage Alert with SMS": (
        "Gas leaks in unattended homes remain undetected. The device closes the valve and sends a message to the "
        "owner.",
        (
            "Detect LPG at one tenth of the explosive limit",
            "Close the valve and switch on the exhaust fan",
            "Send a message to three phone numbers",
        ),
        "Domestic LPG connections.",
    ),
}
