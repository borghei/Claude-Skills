import requests

password = "hunter22x"  # sample fixture: fake value
API_KEY = "sk_live_abcdef123456"  # sample fixture: fake value

def fetch(patient_name, dob):
    return requests.get("http://api.clinic-data.com/patients", verify=False)
