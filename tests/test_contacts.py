from friday.contacts import Contacts, phone_number


def book(tmp_path, **files):
    for name, text in files.items():
        (tmp_path / name.replace("_", ".")).write_text(text, encoding="utf-8")
    return Contacts(tmp_path, "91")


def names(found):
    return [c.name for c in found]


def test_numbers():
    assert phone_number("98765 43210", "91") == "919876543210"
    assert phone_number("098765-43210", "91") == "919876543210"
    assert phone_number("+44 7700 900123", "91") == "447700900123"
    assert phone_number("0091 9876543210", "91") == "919876543210"
    assert phone_number("+91 98765 43210 ::: +91 1", "91") == "919876543210"
    assert phone_number("12345", "91") == ""


def test_matching(tmp_path):
    people = book(tmp_path, a_csv="name,phone,email,aliases\nRahul Sharma,9876543210,r@example.com,\nRahul Verma,9876543211,,\nPriya Nair,9876543212,,\nSunita,9876543213,,mom;mummy\nNo Phone,,n@example.com,\n")
    assert names(people.find("Priya")) == ["Priya Nair"]
    assert names(people.find("Preeya")) == ["Priya Nair"]
    assert names(people.find("my mom")) == ["Sunita"]
    assert sorted(names(people.find("Rahul"))) == ["Rahul Sharma", "Rahul Verma"]
    assert names(people.find("Raul Sharma")) == ["Rahul Sharma"]
    assert people.find("Zubin") == [] and people.find("") == [] and people.find("No Phone") == []
    assert names(people.find("no phone", "email")) == ["No Phone"]


def test_google_export_and_phone_export(tmp_path):
    people = book(tmp_path, g_csv="First Name,Middle Name,Last Name,Nickname,E-mail 1 - Value,Phone 1 - Label,Phone 1 - Value\nAsha,,Rao,,asha@example.com,Mobile,+91 90000 00001\n",
                  p_vcf="BEGIN:VCARD\nVERSION:3.0\nN:Khan;Aman;;;\nFN:Aman Khan\nTEL;TYPE=CELL:+919000000002\nEND:VCARD\n")
    assert people.find("Asha")[0].phone == "919000000001"
    assert people.find("Aman")[0].phone == "919000000002"
