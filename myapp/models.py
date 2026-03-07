from django.contrib.auth.models import User
from django.db import models

# Create your models here.
class CareTakerTable(models.Model):
    name = models.CharField(max_length=200)
    email = models.CharField(max_length=200)
    phone = models.BigIntegerField()
    place = models.CharField(max_length=200)
    post = models.CharField(max_length=200)
    qualification = models.CharField(max_length=200)
    pin = models.IntegerField()
    photo = models.FileField()
    status = models.CharField(max_length=200,default='pending')
    LOGIN = models.ForeignKey(User,on_delete=models.CASCADE)

class TutorialTable(models.Model):
    title = models.CharField(max_length=200)
    description = models.CharField(max_length=800)
    video = models.FileField()
    date = models.DateField()

class DoubtTable(models.Model):
    doubt = models.CharField(max_length=200)
    description = models.CharField(max_length=800)
    reply = models.CharField(max_length=800,default='pending')
    date = models.DateField()
    CARETAKER = models.ForeignKey(CareTakerTable,on_delete=models.CASCADE)

class ComplaintTable(models.Model):
    complaint = models.CharField(max_length=800)
    reply = models.CharField(max_length=800, default='pending')  # Fixed: added default
    date = models.DateField()
    CARETAKER = models.ForeignKey(CareTakerTable,on_delete=models.CASCADE)

class FeedbackTable(models.Model):
    feedback = models.CharField(max_length=800)
    rating=models.FloatField()
    date = models.DateField()
    CARETAKER = models.ForeignKey(CareTakerTable,on_delete=models.CASCADE)

class PatientTable(models.Model):
    name = models.CharField(max_length=200)
    place = models.CharField(max_length=200)
    gender = models.CharField(max_length=200)
    age = models.IntegerField()
    photo = models.FileField()
    CARETAKER = models.ForeignKey(CareTakerTable,on_delete=models.CASCADE)

class PatientRequest(models.Model):
    PATIENT = models.ForeignKey(PatientTable,on_delete=models.CASCADE)
    request_time = models.DateTimeField(auto_now_add=True)  # Single source of truth for date+time
    request = models.TextField()
    status = models.CharField(max_length=200,default='pending')
    # date field removed — derived from request_time in views to avoid data inconsistency

class SOSRequest(models.Model):
    PATIENT = models.ForeignKey(PatientTable,on_delete=models.CASCADE)
    request_time = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=200,default='Pending') # Pending, Acknowledged
    reason = models.CharField(max_length=200, default='Patient requested immediate assistance') # AI reason
    date = models.DateField(auto_now_add=True)

class SmartDevice(models.Model):
    device_id = models.CharField(max_length=255)
    firebase_node = models.CharField(max_length=255)
    status = models.CharField(max_length=255, default='available')

class DeviceAllocation(models.Model):
    DEVICE = models.ForeignKey(SmartDevice, on_delete=models.CASCADE)
    PATIENT = models.ForeignKey(PatientTable, on_delete=models.CASCADE)
    CARETAKER = models.ForeignKey(CareTakerTable, on_delete=models.CASCADE)
