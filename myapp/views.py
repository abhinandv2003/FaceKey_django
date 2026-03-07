from datetime import datetime, timedelta

from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User, Group
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone

from myapp.models import *


# Create your views here.
def LoginScreen(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user=authenticate(request, username=username, password=password)
        if user is not None:
            if user.groups.filter(name='admin').exists():
                login(request, user)
                return redirect('/myapp/AdminHome/')
            else:
                return redirect('/myapp/LoginScreen/')
        else:
            return redirect('/myapp/LoginScreen/')

    return render(request,'login_page.html')

def Logout(request):
    logout(request)
    return redirect('/myapp/LoginScreen/')

def AdminHome(request):
    ob=TutorialTable.objects.all()
    caretaker=CareTakerTable.objects.filter(status='Accepted').count()
    doubts=DoubtTable.objects.filter(reply='pending').count()
    average_val = FeedbackTable.objects.aggregate(Avg('rating'))['rating__avg'] or 0
    formatted_average = round(float(average_val), 1)
    return render(request,'home_page.html',{'data':ob,'caretaker':caretaker,'doubts':doubts,'average_val':formatted_average})


def TutorialVideos(request):
    video=request.FILES['video']
    title=request.POST['title']
    description=request.POST['description']
    ob=TutorialTable()
    ob.video=video
    ob.title=title
    ob.description=description
    ob.date=datetime.today()
    ob.save()
    return redirect('/myapp/AdminHome/')

def UpdateTutorialVideo(request,id):
    title=request.POST['title']
    description=request.POST['description']
    ob=TutorialTable.objects.get(id=id)
    ob.title=title
    ob.description=description
    if 'video' in request.FILES:
        video = request.FILES['video']
        ob.video = video
        ob.save()
    ob.date=datetime.today()
    ob.save()
    return redirect('/myapp/AdminHome/')

def DeleteTutorialVideo(request,id):
    TutorialTable.objects.filter(id=id).delete()
    return redirect('/myapp/AdminHome/')

def Caretakers(request):
    ob=CareTakerTable.objects.all()
    return render(request,'view_caretakers.html',{'data':ob})

def AcceptCareTaker(request,id):
    ob=CareTakerTable.objects.get(id=id)
    ob.status='Accepted'
    ob.save()
    return redirect('/myapp/Caretakers/')

def RejectCareTaker(request,id):
    ob=CareTakerTable.objects.get(id=id)
    ob.status='Rejected'
    ob.save()
    return redirect('/myapp/Caretakers/')

def AdminViewComplaints(request):
    ob=ComplaintTable.objects.all()
    return render(request,'view_complaints.html',{'data':ob})

def ReplyComplaint(request,id):
    reply=request.POST['reply']
    ob=ComplaintTable.objects.get(id=id)
    ob.reply=reply
    ob.date=datetime.today()
    ob.save()
    return redirect('/myapp/AdminViewComplaints/')

def AdminViewDoubts(request):
    ob=DoubtTable.objects.all()
    return render(request,'view_doubts.html',{'data':ob})

def ReplyDoubts(request,id):
    reply=request.POST['reply']
    ob=DoubtTable.objects.get(id=id)
    ob.reply=reply
    ob.date=datetime.today()
    ob.save()
    return redirect('/myapp/AdminViewDoubts/')


def AdminViewFeedbacks(request):
    ob = FeedbackTable.objects.all()
    average_val = FeedbackTable.objects.aggregate(Avg('rating'))['rating__avg'] or 0
    formatted_average = round(float(average_val), 1)
    return render(request, 'view_feedbacks.html', {'data': ob,'average': formatted_average})

def AdminManageDevices(request):
    ob = SmartDevice.objects.all()
    allocations = DeviceAllocation.objects.all()
    
    device_data = []
    for d in ob:
        alloc = allocations.filter(DEVICE=d).first()
        device_data.append({
            'device': d,
            'allocated_to': alloc.PATIENT.name if alloc else None,
            'allocation_id': alloc.id if alloc else None
        })
        
    patients = PatientTable.objects.all()
    caretakers = CareTakerTable.objects.all()
    
    return render(request, 'view_smart_devices.html', {
        'data': device_data,
        'patients': patients,
        'caretakers': caretakers
    })

def AdminDeallocateDevice(request, id):
    alloc = DeviceAllocation.objects.get(id=id)
    device = alloc.DEVICE
    device.status = 'available'
    device.save()
    alloc.delete()
    return redirect('/myapp/AdminManageDevices/')

def AddSmartDevice(request):
    if request.method == 'POST':
        device_id = request.POST['device_id']
        firebase_node = request.POST['firebase_node']
        ob = SmartDevice()
        ob.device_id = device_id
        ob.firebase_node = firebase_node
        ob.status = 'available'
        ob.save()
    return redirect('/myapp/AdminManageDevices/')

def DeleteSmartDevice(request, id):
    SmartDevice.objects.filter(id=id).delete()
    return redirect('/myapp/AdminManageDevices/')

########################################
@csrf_exempt
@require_POST
def FlutterLogin(request):
    username = request.POST['username']
    password = request.POST['password']
    user=authenticate(request, username=username, password=password)
    print(user)
    if user is not None:
        if user.groups.filter(name='care_taker').exists():
            ob=CareTakerTable.objects.get(LOGIN=user)
            if ob.status=='Accepted':
                return JsonResponse({'status':'ok','lid':user.id})
            elif ob.status=='Rejected':
                return JsonResponse({'status':'reject'})
            elif ob.status=='pending':
                return JsonResponse({'status':'pending'})
        else:
            return JsonResponse({'status':'fail'})
    else:
        return JsonResponse({'status': 'fail'})

@csrf_exempt
@require_POST
def CareTakerRegistration(request):
    name=request.POST['name']
    email=request.POST['email']
    phone=request.POST['phone']
    place=request.POST['place']
    post=request.POST['post']
    qualification=request.POST['qualification']
    pin=request.POST['pin']
    photo=request.FILES['photo']
    username=request.POST['username']
    password=request.POST['password']

    ob=CareTakerTable()
    ob.name=name
    ob.email=email
    ob.phone=phone
    ob.place=place
    ob.post=post
    ob.qualification=qualification
    ob.pin=pin
    ob.photo=photo
    if User.objects.filter(username=username).exists():
        return JsonResponse({'status':'email'})
    if User.objects.filter(email=email).exists():
        return JsonResponse({'status':'email'})
    user=User.objects.create(username=username,password=make_password(password),email=email)
    user.save()
    user.groups.add(Group.objects.get(name='care_taker'))
    ob.LOGIN=user
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
def CaretakerViewTutotrial(request):
    ob=TutorialTable.objects.all()
    mdata=[]
    for i in ob:
        data={
            'title':i.title,
            'description':i.description,
            'video':i.video.url,
            'date':i.date,
        }
        mdata.append(data)
    return JsonResponse({'status':'ok','data':mdata})

@csrf_exempt
@require_POST
def ViewProfile(request):
    lid=request.POST['lid']
    ob=CareTakerTable.objects.get(LOGIN__id=lid)
    data={
        'name':ob.name,
        'email':ob.email,
        'photo':ob.photo.url,
        'place':ob.place,
        'qualification':ob.qualification,
        'pin':str(ob.pin),
        'post':ob.post,
        'phone':str(ob.phone),
    }
    return JsonResponse({'status':'ok','data':data})

@csrf_exempt
@require_POST
def UpdateProfile(request):
    name=request.POST['name']
    email=request.POST['email']
    phone=request.POST['phone']
    place=request.POST['place']
    post=request.POST['post']
    qualification=request.POST['qualification']
    pin=request.POST['pin']
    lid=request.POST['lid']

    ob=CareTakerTable.objects.get(LOGIN__id=lid)
    ob.name=name
    ob.email=email
    ob.phone=phone
    ob.place=place
    ob.post=post
    ob.qualification=qualification
    ob.pin=pin
    if 'photo' in request.FILES:
        photo = request.FILES['photo']
        ob.photo = photo
        ob.save()
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
@require_POST
def AskDoubt(request):
    lid=request.POST['lid']
    doubt=request.POST['doubt']
    description=request.POST['description']
    ob=DoubtTable()
    ob.CARETAKER=CareTakerTable.objects.get(LOGIN__id=lid)
    ob.doubt=doubt
    ob.description=description
    ob.date=datetime.today()
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
@require_POST
def ViewDoubts(request):
    lid=request.POST['lid']
    ob=DoubtTable.objects.filter(CARETAKER__LOGIN__id=lid)
    mdata=[]
    for i in ob:
        data={
            'doubt':i.doubt,
            'description':i.description,
            'date':i.date,
            'reply':i.reply,
        }
        mdata.append(data)
    return JsonResponse({'status':'ok','data':mdata})


@csrf_exempt
@require_POST
def SendComplaint(request):
    lid=request.POST['lid']
    complaint=request.POST['complaint']
    ob=ComplaintTable()
    ob.CARETAKER=CareTakerTable.objects.get(LOGIN__id=lid)
    ob.complaint=complaint
    ob.reply='pending'
    ob.date=datetime.today()
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
@require_POST
def ViewComplaints(request):
    lid=request.POST['lid']
    ob=ComplaintTable.objects.filter(CARETAKER__LOGIN__id=lid)
    mdata=[]
    for i in ob:
        data={
            'complaint':i.complaint,
            'date':i.date,
            'reply':i.reply,
        }
        mdata.append(data)
    return JsonResponse({'status':'ok','data':mdata})

@csrf_exempt
@require_POST
def SendFeedback(request):
    lid=request.POST['lid']
    feedback=request.POST['feedback']
    rating=request.POST['rating']
    ob=FeedbackTable()
    ob.CARETAKER=CareTakerTable.objects.get(LOGIN__id=lid)
    ob.feedback=feedback
    ob.rating=rating
    ob.date=datetime.today()
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
def ViewUserFeedbacks(request):
    ob=FeedbackTable.objects.all()
    mdata=[]
    for i in ob:
        data={
            'feedback':i.feedback,
            'date':i.date,
            'rating':str(int(i.rating)),
            'caretaker':i.CARETAKER.name,
            'photo':i.CARETAKER.photo.url,
        }
        mdata.append(data)
    return JsonResponse({'status':'ok','data':mdata})

@csrf_exempt
@require_POST
def UserChangePassword(request):
    lid=request.POST['lid']
    current_password = request.POST['current_password']
    new_password = request.POST['new_password']
    user = User.objects.get(id=lid)
    f = check_password(current_password, user.password)
    if f:
        user.set_password(new_password)
        user.save()
        return JsonResponse({'status': 'ok'})
    else:
        return JsonResponse({'status': 'fail'})

@csrf_exempt
@require_POST
def ManagePatients(request):
    lid=request.POST['lid']
    name=request.POST['name']
    photo=request.FILES['photo']
    age=request.POST['age']
    gender=request.POST['gender']
    place=request.POST['place']
    ob=PatientTable()
    ob.name=name
    ob.age=age
    ob.gender=gender
    ob.place=place
    ob.photo=photo
    ob.CARETAKER=CareTakerTable.objects.get(LOGIN__id=lid)
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
@require_POST
def UpdatePatients(request):
    pid=request.POST['pid']
    name = request.POST['name']
    age = request.POST['age']
    gender = request.POST['gender']
    place = request.POST['place']
    ob = PatientTable.objects.get(id=pid)
    ob.name = name
    ob.age = age
    ob.gender = gender
    ob.place = place
    if 'photo' in request.FILES:
        photo = request.FILES['photo']
        ob.photo = photo
        ob.save()
    ob.save()
    return JsonResponse({'status': 'ok'})

@csrf_exempt
@require_POST
def ViewPatients(request):
    lid=request.POST['lid']
    ob=PatientTable.objects.filter(CARETAKER__LOGIN__id=lid)
    mdata=[]
    for i in ob:
        data={
            'id':str(i.id),
            'patient':i.name,
            'age':str(i.age),
            'gender':i.gender,
            'place':i.place,
            'photo':i.photo.url,
        }
        mdata.append(data)
    return JsonResponse({'status':'ok','data':mdata})

@csrf_exempt
@require_POST
def DeletePatients(request):
    pid=request.POST['pid']
    PatientTable.objects.get(id=pid).delete()
    return JsonResponse({'status':'ok'})

@csrf_exempt
@require_POST
def PatientRequestDetect(request):
    pid=request.POST.get('pid')
    req=request.POST.get('request')
    if not req:
        return JsonResponse({'status': 'fail', 'message': 'No request text provided'})
    ob=PatientRequest()
    if pid:
        patient = PatientTable.objects.get(id=pid)
        ob.PATIENT=patient
        ob.request=req
        # date is auto_now_add=True via request_time, no manual set needed
        ob.save()

        # Trigger WebSocket update for Caretaker
        try:
            channel_layer = get_channel_layer()
            caretaker_id = patient.CARETAKER.LOGIN.id
            async_to_sync(channel_layer.group_send)(
                f"caretaker_{caretaker_id}",
                {
                    "type": "new_patient_request",
                    "message": f"New Request from {patient.name}: {req}"
                }
            )
        except Exception as e:
            print("WebSocket push failed:", e)

        return JsonResponse({'status':'ok'})
    else:
        return JsonResponse({'status':'fail', 'message':'No pid provided'})


@csrf_exempt
@require_POST
def ViewPatientRequest(request):
    lid=request.POST['lid']
    # Return pending requests + resolved requests from the last 24 hours
    cutoff = timezone.now() - timedelta(hours=24)
    ob=PatientRequest.objects.filter(
        PATIENT__CARETAKER__LOGIN__id=lid
    ).filter(
        Q(status='pending') |
        Q(status='Resolved', request_time__gte=cutoff)
    ).order_by('-request_time')

    mdata=[]
    for i in ob:
        data={
            'id':i.id,
            'name':i.PATIENT.name,
            'photo':i.PATIENT.photo.url,
            'request_time': i.request_time.isoformat(),  # ISO8601 for Flutter parsing
            'request':i.request,
            'status':i.status,
            'date': i.request_time.date().isoformat(),  # Derived from request_time
        }
        mdata.append(data)
    return JsonResponse({'status':'ok','data':mdata})

@csrf_exempt
@require_POST
def UpdatePatientRequest(request):
    rid=request.POST['rid']
    ob=PatientRequest.objects.get(id=rid)
    ob.status='Resolved'
    ob.save()
    return JsonResponse({'status':'ok'})

@csrf_exempt
@require_POST
def DeletePatientRequest(request):
    """Delete a request record from history. Only resolved requests can be deleted."""
    rid = request.POST.get('rid')
    if not rid:
        return JsonResponse({'status': 'fail', 'message': 'No rid provided'})
    try:
        ob = PatientRequest.objects.get(id=rid)
        ob.delete()
        return JsonResponse({'status': 'ok'})
    except PatientRequest.DoesNotExist:
        return JsonResponse({'status': 'fail', 'message': 'Request not found'})

@csrf_exempt
@require_POST
def PatientFrequentRequests(request):
    pid = request.POST.get('pid')

    if pid:
        data = (
            PatientRequest.objects
            .filter(PATIENT__id=pid)
            .values('request')
            .annotate(count=Count('request'))
            .order_by('-count')[:5]
        )

        return JsonResponse({
            'status': 'ok',
            'data': list(data)
        })
    else:
        return JsonResponse({'status':'fail', 'message':'No pid provided'})

@csrf_exempt
@require_POST
def TriggerSOS(request):
    pid = request.POST.get('pid')
    reason = request.POST.get('reason', 'Manual Emergency Button Pressed')
    if pid:
        ob = SOSRequest()
        ob.PATIENT = PatientTable.objects.get(id=pid)
        ob.status = 'Pending'
        ob.reason = reason
        ob.save()
        return JsonResponse({'status':'ok', 'sos_id': ob.id})
    return JsonResponse({'status':'fail', 'message':'No pid provided'})

@csrf_exempt
@require_POST
def CheckSOS(request):
    lid = request.POST.get('lid')
    if not lid:
        return JsonResponse({'status':'fail', 'message':'No lid provided'})

    ob = SOSRequest.objects.filter(PATIENT__CARETAKER__LOGIN__id=lid, status='Pending')
    mdata = []
    for i in ob:
        data = {
            'id': i.id,
            'name': i.PATIENT.name,
            'photo': i.PATIENT.photo.url if i.PATIENT.photo else '',
            'request_time': i.request_time.isoformat(),
            'status': i.status,
            'reason': i.reason,
            'date': i.request_time.date().isoformat(),
        }
        mdata.append(data)
    return JsonResponse({'status':'ok', 'data': mdata})

@csrf_exempt
@require_POST
def AcknowledgeSOS(request):
    sos_id = request.POST.get('sos_id')
    try:
        ob = SOSRequest.objects.get(id=sos_id)
        ob.status = 'Acknowledged'
        ob.save()
        return JsonResponse({'status':'ok'})
    except:
        return JsonResponse({'status':'fail'})

@csrf_exempt
@require_POST
def CheckSOSAck(request):
    sos_id = request.POST.get('sos_id')
    try:
        ob = SOSRequest.objects.get(id=sos_id)
        return JsonResponse({'status':'ok', 'sos_status': ob.status})
    except:
        return JsonResponse({'status':'fail'})

import json
@csrf_exempt
def AllocateDevice(request):
    try:
        if request.body:
            try:
                data = json.loads(request.body)
                pid = data.get('pid')
                device_id = data.get('device_id')
                cid = data.get('cid')
            except:
                pid = request.POST.get('pid')
                device_id = request.POST.get('device_id')
                cid = request.POST.get('cid')
        else:
            pid = request.POST.get('pid')
            device_id = request.POST.get('device_id')
            cid = request.POST.get('cid')
            
        patient = PatientTable.objects.get(id=pid)
        caretaker = CareTakerTable.objects.get(LOGIN_id=cid)
        device = SmartDevice.objects.get(id=device_id)
        
        allocation, created = DeviceAllocation.objects.get_or_create(DEVICE=device, defaults={'PATIENT':patient, 'CARETAKER':caretaker})
        if not created:
            allocation.PATIENT = patient
            allocation.CARETAKER = caretaker
            allocation.save()
            
        device.status = 'allocated'
        device.save()
            
        return JsonResponse({'status': 'ok'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})

@csrf_exempt
def DeallocateDevice(request):
    try:
        if request.body:
            try:
                data = json.loads(request.body)
                pid = data.get('pid')
            except:
                pid = request.POST.get('pid')
        else:
            pid = request.POST.get('pid')
            
        allocations = DeviceAllocation.objects.filter(PATIENT_id=pid)
        for alloc in allocations:
            device = alloc.DEVICE
            device.status = 'available'
            device.save()
            alloc.delete()
            
        return JsonResponse({'status': 'ok'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})

@csrf_exempt
def GetDeviceAllocation(request):
    try:
        if request.body:
            try:
                data = json.loads(request.body)
                pid = data.get('pid')
            except:
                pid = request.POST.get('pid')
        else:
            pid = request.POST.get('pid')
            
        if pid:
            allocations = DeviceAllocation.objects.filter(PATIENT_id=pid)
            if allocations.exists():
                allocation = allocations.first()
                return JsonResponse({
                    'status': 'ok',
                    'allocated': True,
                    'device_id': allocation.DEVICE.device_id,
                    'firebase_node': allocation.DEVICE.firebase_node
                })
        return JsonResponse({'status': 'ok', 'allocated': False})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})
        
@csrf_exempt
def GetAvailableDevices(request):
    try:
        devices = SmartDevice.objects.all()
        res = []
        for d in devices:
            res.append({
                'id': d.id,
                'device_id': d.device_id,
                'firebase_node': d.firebase_node,
                'status': d.status
            })
        return JsonResponse({'status': 'ok', 'data': res})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)})
